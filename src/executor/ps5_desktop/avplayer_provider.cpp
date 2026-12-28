// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later



#include "avplayer_provider.h"
#include "avplayer_abi.h"
#include "avplayer_provenance.h"
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "exact_nid_index.h"
#endif
#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <deque>
#include <memory>
#include <mutex>
#include <string>
#include <unordered_map>
#include <vector>
extern "C" {
#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <libavutil/imgutils.h>
#include <libswresample/swresample.h>
#include <libswscale/swscale.h>
}
#ifdef __ANDROID__
#include <android/log.h>
#include <unistd.h>
#endif

namespace Lsx4::Ps5Desktop::AvPlayer {
namespace {
constexpr std::int32_t Invalid = -2140536831, Failed = -2140536830,
    NoMemory = -2140536829, Unsupported = -2140536828;
constexpr std::array<std::string_view, 27> Symbols{
    "aS66RI0gGgo", "o9eWRkSL+M4", "HD1YKVU26-M", "KMcEa+rHsIo", "x8uvuFOPZhU",
    "hdTyRzCXQeQ", "d8FcbzfAdQw", "ctTAcF5DiKQ", "BOVKAzRmuTQ", "ODJK2sn9w4A",
    "buMCiJftcfw", "ET4Gr-Uu07s", "NxSdL9t-KXk", "ZC17w3vB5Lo", "9y5v+fGN4Wk",
    "w5moABNwnRY", "k-q+xOxdc3E", "N6Oy-EjduiY", "OVths0xGfho", "av8Z++94rs0",
    "o3+RWnHViSg", "JdksQu8pNdQ", "Wnp1OVcrZgk", "UbQoYawOsfY", "wwM99gjFf1Y",
    "XC9wM+xULz8", "NkJwDzKmIlw"};
using Clock = std::chrono::steady_clock;
std::mutex provenance_mutex;
std::unique_ptr<BoundedProvenance> provenance;
std::atomic<bool> provenance_enabled{};
bool ProbeSample(std::uint64_t n) { return n<=16u || (n<=1024u && (n&(n-1u))==0u); }
void Trace(const char* what, std::int64_t a = 0, std::int64_t b = 0) {
    {
        const std::lock_guard lock(provenance_mutex);
        if(provenance)provenance->Append(what,a,b);
    }
#ifdef __ANDROID__
    __android_log_print(ANDROID_LOG_INFO, "LSX4-PS5-AV", "%s a=%lld b=%lld",
                        what, static_cast<long long>(a), static_cast<long long>(b));
#else
    std::fprintf(stderr, "PS5-AV %s a=%lld b=%lld\n", what,
                 static_cast<long long>(a), static_cast<long long>(b));
#endif
}
std::uint64_t Millis(std::int64_t value, AVRational base) {
    return value == AV_NOPTS_VALUE ? 0 : std::max<std::int64_t>(0,
        av_rescale_q(value, base, AVRational{1, 1000}));
}
void Language(char* out, AVStream* stream) {
    std::memcpy(out, "und", 4);
    if (auto* tag = av_dict_get(stream->metadata, "language", nullptr, 0); tag && tag->value) {
        std::memset(out, 0, 4);
        std::memcpy(out, tag->value, std::min<std::size_t>(3, std::strlen(tag->value)));
    }
}
struct Decoder {
    int id{-1};
    AVCodecContext* codec{};
    AVFrame* frame{};
    std::deque<AVPacket*> packets;
    std::size_t queued_bytes{};
    bool flushed{}, ended{}, ready{};
    ~Decoder() { Clear(); }
    void Clear() {
        for (auto* p : packets) av_packet_free(&p);
        packets.clear(); queued_bytes = 0;
        av_frame_free(&frame); avcodec_free_context(&codec);
        flushed = ended = ready = false;
    }
    void Rewind() {
        for (auto* p : packets) av_packet_free(&p);
        packets.clear(); queued_bytes = 0;
        if (codec) avcodec_flush_buffers(codec);
        if (frame) av_frame_unref(frame);
        flushed = ended = ready = false;
    }
};
struct Player {
    GuestAccess access;
    InitData init;
    GuestFile file;
    AVIOContext* io{};
    AVFormatContext* format{};
    Decoder video, audio;
    SwsContext* sws{};
    SwrContext* swr{};
    std::vector<std::unique_ptr<GuestBuffer>> pictures;
    std::unique_ptr<GuestBuffer> pcm;
    std::vector<std::uint8_t> converted;
    std::size_t picture_index{};
    std::uint64_t frames{}, samples{}, start_ms{};
    std::uint64_t video_requests{};
    std::uint64_t event_probes{};
    std::uint64_t stream_probes{};
    std::atomic<std::uint64_t> video_contentions{};
    Clock::time_point clock{}, pause_clock{};
    Clock::duration paused_time{};
    std::recursive_mutex mutex;
    std::atomic_flag emitting = ATOMIC_FLAG_INIT;
    std::atomic<bool> active_snapshot{false};
    std::atomic<std::uint64_t> time_snapshot{};
    bool busy{}, closed{}, playing{}, paused{}, demux_eof{}, failed{}, loop{}, software2{};
    bool seek_video_frame_pending{};
    std::deque<std::pair<std::int32_t, std::int32_t>> events;
    explicit Player(GuestAccess a, InitData i) : access(std::move(a)), init(i),
        file(access, init.memory, init.file) {}
    ~Player() { Close(); }
    static int Read(void* opaque, std::uint8_t* out, int bytes) {
        if (bytes <= 0) return AVERROR(EINVAL);
        const int n = static_cast<Player*>(opaque)->file.Read({out, static_cast<std::size_t>(bytes)});
        return n > 0 ? n : n == 0 ? AVERROR_EOF : AVERROR(EIO);
    }
    static std::int64_t Seek(void* opaque, std::int64_t offset, int whence) {
        auto& f = static_cast<Player*>(opaque)->file;
        if (whence == AVSEEK_SIZE) return f.Size();
        return f.Seek(offset, whence & ~AVSEEK_FORCE);
    }
    static int ExternalIo(AVFormatContext*, AVIOContext**, const char*, int, AVDictionary**) {
        return AVERROR(ENOSYS);
    }
    void ClearDecode() {
        video.Clear(); audio.Clear(); pictures.clear(); pcm.reset(); converted.clear();
        sws_freeContext(sws); sws = nullptr; swr_free(&swr);
        picture_index = 0; playing = paused = seek_video_frame_pending = false;
        active_snapshot.store(false);
    }
    void Close() {
        closed = true;
        ClearDecode();
        avformat_close_input(&format);
        if (io) { av_freep(&io->buffer); avio_context_free(&io); }
        file.Close(); events.clear();
    }
    int Error(const char* context, int error) {
        if (!failed) {
            Trace(context, error); events.emplace_back(0x20, Failed);
        }
        failed = true; playing = false;
        active_snapshot.store(false);
        return Failed;
    }
    int Open(const std::string& path, std::uint32_t type) {
        if (format || io) return Failed;
        if (type > 2) return Unsupported;
        if (!file.Open(path)) return Error("guest-file-open-failed", 0);
        auto* buffer = static_cast<std::uint8_t*>(av_malloc(GuestFile::ChunkBytes));
        if (!buffer) { file.Close(); return NoMemory; }
        io = avio_alloc_context(buffer, GuestFile::ChunkBytes, 0, this, Read, nullptr, Seek);
        if (!io) { av_free(buffer); file.Close(); return NoMemory; }
        format = avformat_alloc_context();
        if (!format) return NoMemory;
        format->pb = io;
        format->flags |= AVFMT_FLAG_CUSTOM_IO;
        format->io_open = ExternalIo;

        format->probesize = 8 * 1024 * 1024;
        format->max_analyze_duration = 5 * AV_TIME_BASE;
        int rc = avformat_open_input(&format, nullptr, nullptr, nullptr);
        if (rc < 0) return Error("demux-open-failed", rc);
        rc = avformat_find_stream_info(format, nullptr);
        if (rc < 0) return Error("stream-info-failed", rc);
        Trace("source-ready", format->nb_streams, file.Size());
        events.emplace_back(2, 0);
        return 0;
    }
    int Enable(std::uint32_t id, bool enable) {
        if (!format || id >= format->nb_streams || playing) return Invalid;
        const auto* p = format->streams[id]->codecpar;
        if (!avcodec_find_decoder(p->codec_id)) return Unsupported;
        auto* d = p->codec_type == AVMEDIA_TYPE_VIDEO ? &video :
                  p->codec_type == AVMEDIA_TYPE_AUDIO ? &audio : nullptr;
        if (!d) return Unsupported;
        if (enable) d->id = static_cast<int>(id);
        else if (d->id == static_cast<int>(id)) d->id = -1;
        else return Invalid;
        return 0;
    }
    bool OpenDecoder(Decoder& d) {
        if (d.id < 0) return true;
        const auto* p = format->streams[d.id]->codecpar;
        const auto* codec = avcodec_find_decoder(p->codec_id);
        if (!codec) return false;
        d.codec = avcodec_alloc_context3(codec); d.frame = av_frame_alloc();
        if (!d.codec || !d.frame || avcodec_parameters_to_context(d.codec, p) < 0) return false;
        d.codec->thread_count = 2;
        return avcodec_open2(d.codec, codec, nullptr) >= 0;
    }
    int Start(std::uint64_t ms = 0) {
        if (!format || failed) return Failed;
        ClearDecode();
        if (video.id < 0 && audio.id < 0) {
            for (unsigned i = 0; i < format->nb_streams; ++i) {
                const auto* p = format->streams[i]->codecpar;
                if (!avcodec_find_decoder(p->codec_id)) continue;
                if (p->codec_type == AVMEDIA_TYPE_VIDEO && video.id < 0) video.id = i;
                if (p->codec_type == AVMEDIA_TYPE_AUDIO && audio.id < 0) audio.id = i;
            }
        }
        if ((video.id < 0 && audio.id < 0) || !OpenDecoder(video) || !OpenDecoder(audio)) {
            ClearDecode(); return Error("codec-open-failed", 0);
        }
        const int rc = Jump(ms);
        if (rc) { ClearDecode(); return rc; }
        playing = true; events.emplace_back(3, 0);
        active_snapshot.store(true);
        Trace("play", video.id, audio.id);
        return 0;
    }
    int Jump(std::uint64_t ms) {
        if (!format || ms > static_cast<std::uint64_t>(INT64_MAX / 1000)) return Invalid;
        const int rc = avformat_seek_file(format, -1, INT64_MIN, static_cast<std::int64_t>(ms * 1000),
                                         INT64_MAX, 0);
        if (rc < 0) return Error("seek-failed", rc);
        video.Rewind(); audio.Rewind(); swr_free(&swr);
        demux_eof = false; start_ms = ms; clock = pause_clock = Clock::now(); paused_time = {};




        seek_video_frame_pending = paused && playing && video.codec;
        if (provenance_enabled.load(std::memory_order_relaxed))
            Trace("seek-ready", ms, seek_video_frame_pending);
        return 0;
    }
    std::uint64_t Time() const {
        if (!playing) return start_ms;
        return start_ms + std::max<std::int64_t>(0, std::chrono::duration_cast<std::chrono::milliseconds>(
            (paused ? pause_clock : Clock::now()) - clock - paused_time).count());
    }
    bool Decode(Decoder& d) {
        if (d.ready) return true;
        if (!d.codec || d.ended || !playing) return false;

        for (unsigned n = 0; n < 512; ++n) {
            int rc = avcodec_receive_frame(d.codec, d.frame);
            if (!rc) { d.ready = true; return true; }
            if (rc == AVERROR_EOF) { d.ended = true; return false; }
            if (rc != AVERROR(EAGAIN)) { Error("receive-frame-failed", rc); return false; }
            if (!d.packets.empty()) {
                auto* packet = d.packets.front();
                rc = avcodec_send_packet(d.codec, packet);
                if (rc == AVERROR(EAGAIN)) return false;
                d.packets.pop_front(); d.queued_bytes -= packet->size;
                av_packet_free(&packet);
                if (rc < 0) { Error("send-packet-failed", rc); return false; }
                continue;
            }
            if (demux_eof) {
                if (d.flushed) return false;
                rc = avcodec_send_packet(d.codec, nullptr);
                if (rc == AVERROR(EAGAIN)) return false;
                if (rc < 0 && rc != AVERROR_EOF) { Error("drain-failed", rc); return false; }
                d.flushed = true; continue;
            }
            auto* packet = av_packet_alloc();
            if (!packet) { Error("packet-allocation-failed", 0); return false; }
            rc = av_read_frame(format, packet);
            if (rc < 0) {
                av_packet_free(&packet);
                if (rc == AVERROR_EOF) { demux_eof = true; continue; }
                Error("demux-read-failed", rc); return false;
            }
            auto* target = packet->stream_index == video.id ? &video :
                           packet->stream_index == audio.id ? &audio : nullptr;
            if (!target) { av_packet_free(&packet); continue; }
            if (packet->size < 0 || target->packets.size() >= 4096 ||
                static_cast<std::size_t>(packet->size) > 64 * 1024 * 1024 - target->queued_bytes) {
                av_packet_free(&packet); Error("packet-queue-bound", 0); return false;
            }
            target->queued_bytes += packet->size; target->packets.push_back(packet);
        }
        return false;
    }
    void EndIfDrained() {
        if (!playing || !demux_eof || (video.codec && !video.ended) || (audio.codec && !audio.ended)) return;
        if (loop) {
            if (!Jump(0)) events.emplace_back(0x20, -2140536671);
        } else {
            start_ms = Time(); playing = false; events.emplace_back(1, 0);
            active_snapshot.store(false);
            Trace("drained-end", frames, samples);
        }
    }
    void Info(std::uint32_t id, StreamInfoEx& out) const {
        const auto* s = format->streams[id]; const auto* p = s->codecpar;
        out.size = sizeof(out);
        out.duration = s->duration == AV_NOPTS_VALUE ?
            (format->duration > 0 ? format->duration / 1000 : 0) : Millis(s->duration, s->time_base);
        if (p->codec_type == AVMEDIA_TYPE_VIDEO) {
            out.type = 1; auto& v = out.details.video;
            v.base.width = software2 ? p->width : (p->width + 15) & ~15;
            v.base.height = software2 ? p->height : (p->height + 15) & ~15;
            v.base.aspect = p->height > 0 ? static_cast<float>(p->width) / p->height : 0;
            if (s->sample_aspect_ratio.num > 0 && s->sample_aspect_ratio.den > 0)
                v.base.aspect *= av_q2d(s->sample_aspect_ratio);
            Language(v.base.language, format->streams[id]);
            v.pitch = (v.base.width + 255) & ~255;
            v.luma_depth = v.chroma_depth = 8;
            v.full_range = p->color_range == AVCOL_RANGE_JPEG;
            const auto rate = s->avg_frame_rate.num ? s->avg_frame_rate : s->r_frame_rate;
            v.framerate = rate.den ? av_q2d(rate) : 0;
            v.primaries = p->color_primaries; v.transfer = p->color_trc;
        } else if (p->codec_type == AVMEDIA_TYPE_AUDIO) {
            out.type = 2; auto& a = out.details.audio;
            a.channels = p->ch_layout.nb_channels; a.sample_rate = p->sample_rate;
            Language(a.language, format->streams[id]);
        } else if (p->codec_type == AVMEDIA_TYPE_SUBTITLE) out.type = 3;
    }
    bool Frame(bool is_video, FrameInfoEx& out) {
        auto& d = is_video ? video : audio;
        const bool seek_frame = is_video && paused && seek_video_frame_pending;
        const bool decoded=(!paused || seek_frame) && playing && Decode(d);
        if(is_video && provenance_enabled.load(std::memory_order_relaxed) && ProbeSample(video_requests))
            Trace("video-poll-state",video_requests,(playing?1:0)|(paused?2:0)|(decoded?4:0)|(d.ready?8:0)|(d.ended?16:0));
        if (!decoded) { EndIfDrained(); return false; }
        const auto* s = format->streams[d.id]; auto* f = d.frame;
        out.timestamp = Millis(f->best_effort_timestamp == AV_NOPTS_VALUE ? f->pts :
                               f->best_effort_timestamp, s->time_base);
        if (!seek_frame && out.timestamp > Time() + 1) {
            if(is_video && provenance_enabled.load(std::memory_order_relaxed) && ProbeSample(video_requests))
                Trace("video-future",out.timestamp,Time());
            return false;
        }
        StreamInfoEx info{}; Info(d.id, info); out.details = info.details;
        if (is_video) {
            auto& v = out.details.video;
            if (f->width <= 0 || f->height <= 0 || f->width > 8192 || f->height > 8192 ||
                (f->width & 1) || (f->height & 1) ||
                f->width > static_cast<int>(v.base.width) || f->height > static_cast<int>(v.base.height)) {
                Error("unsupported-frame-dimensions", f->width); return false;
            }
            const auto bytes = static_cast<std::uint32_t>(v.pitch * v.base.height * 3 / 2);
            const auto count = std::clamp(init.framebuffers <= 0 ? 2 : init.framebuffers, 2, 16);
            if (pictures.empty()) {
                for (int i = 0; i < count; ++i) {
                    auto buffer = std::make_unique<GuestBuffer>(access, init.memory);
                    if (!buffer->Allocate(bytes, true)) { Error("video-allocation-failed", bytes); return false; }
                    pictures.push_back(std::move(buffer));
                }
            }
            auto& buffer = *pictures[picture_index];
            if (buffer.Size() != bytes) { Error("video-format-change", bytes); return false; }
            converted.assign(bytes, 0);
            sws = sws_getCachedContext(sws, f->width, f->height, static_cast<AVPixelFormat>(f->format),
                f->width, f->height, AV_PIX_FMT_NV12, SWS_FAST_BILINEAR, nullptr, nullptr, nullptr);
            if (!sws) { Error("video-converter-failed", 0); return false; }
            std::uint8_t* planes[4]{converted.data(), converted.data() + v.pitch * v.base.height};
            int strides[4]{static_cast<int>(v.pitch), static_cast<int>(v.pitch)};
            if (sws_scale(sws, f->data, f->linesize, 0, f->height, planes, strides) != f->height ||
                !buffer.Write(converted.data(), bytes)) { Error("video-copy-failed", bytes); return false; }
            out.data = buffer.Address();
            v.crop_left = f->crop_left; v.crop_right = f->crop_right + v.pitch - f->width;
            v.crop_top = f->crop_top; v.crop_bottom = f->crop_bottom + v.base.height - f->height;
            picture_index = (picture_index + 1) % pictures.size();
            ++frames;


            if (frames <= pictures.size()) Trace("video-upload", out.data, bytes);
            if ((frames & (frames - 1)) == 0 || frames % 300 == 0) Trace("video-frame", frames, out.timestamp);
        } else {
            const int channels = f->ch_layout.nb_channels;
            if (channels <= 0 || channels > 16 || f->nb_samples <= 0 || f->nb_samples > 65536 || f->sample_rate <= 0) {
                Error("unsupported-audio-format", 0); return false;
            }
            if (!swr) {
                if (swr_alloc_set_opts2(&swr, &f->ch_layout, AV_SAMPLE_FMT_S16, f->sample_rate,
                        &f->ch_layout, static_cast<AVSampleFormat>(f->format), f->sample_rate, 0, nullptr) < 0 ||
                    !swr || swr_init(swr) < 0) { Error("audio-converter-failed", 0); return false; }
            }
            const int capacity = swr_get_out_samples(swr, f->nb_samples);
            if (capacity <= 0 || capacity > 131072) { Error("audio-capacity-invalid", capacity); return false; }
            converted.resize(static_cast<std::size_t>(capacity) * channels * 2);
            std::uint8_t* dst[]{converted.data()};
            const int n = swr_convert(swr, dst, capacity, const_cast<const std::uint8_t**>(f->extended_data), f->nb_samples);
            if (n < 0) { Error("audio-convert-failed", n); return false; }
            const auto bytes = static_cast<std::uint32_t>(n * channels * 2);
            if (!bytes) { av_frame_unref(f); d.ready = false; return false; }
            if (!pcm || pcm->Size() < bytes) {
                auto buffer = std::make_unique<GuestBuffer>(access, init.memory);
                if (!buffer->Allocate(bytes)) { Error("audio-allocation-failed", bytes); return false; }
                pcm = std::move(buffer);
            }
            if (!pcm->Write(converted.data(), bytes)) { Error("audio-copy-failed", bytes); return false; }
            out.data = pcm->Address(); out.details.audio.bytes = bytes;
            out.details.audio.channels = channels; out.details.audio.sample_rate = f->sample_rate;
            if (++samples == 1) Trace("audio-frame", bytes, out.timestamp);
        }
        av_frame_unref(f); d.ready = false;
        if (seek_frame) {
            seek_video_frame_pending = false;
            Trace("paused-seek-frame", frames, out.timestamp);
        }
        return true;
    }


    void Events() {
        if (emitting.test_and_set()) return;
        struct Emission { std::atomic_flag& flag; ~Emission() { flag.clear(); } } emission{emitting};
        for (unsigned i = 0; i < 32; ++i) {
            std::pair<std::int32_t, std::int32_t> e;
            {
                std::lock_guard lock(mutex);
                if (closed || events.empty()) return;
                e = events.front(); events.pop_front();
            }
            if (!init.event.callback) continue;
            const bool probe = provenance_enabled.load(std::memory_order_relaxed) &&
                ++event_probes <= 32u;
            if (probe) Trace("event-begin", e.first, init.event.object);
            GuestBuffer data(access, init.memory);
            if (e.first == 0x20 && (!data.Allocate(4) || !data.Write(&e.second, 4))) return;
            std::uint64_t ignored{};
            if (!access.Call(init.event.callback, {init.event.object,
                static_cast<std::uint64_t>(e.first), 0, data.Address()}, ignored)) {
                Trace("event-callback-failed", e.first); return;
            }
            if (probe) Trace("event-end", e.first, ignored);
        }
    }
};
struct Registry {
    std::mutex mutex;
    std::unordered_map<std::uint64_t, std::shared_ptr<Player>> players;
    std::uint64_t next{0x4156500000000001ull};
};
Registry& Players() { static auto* r = new Registry; return *r; }
bool ReadPath(const GuestAccess& access, std::uint64_t address, std::string& path, std::uint32_t length = 0) {
    if (!address || length > 4095) return false;
    for (unsigned i = 0; i < (length ? length : 4096); ++i) {
        char c{};
        if (address > UINT64_MAX - i || !access.read(address + i, &c, 1)) return false;
        if (!c) return !path.empty() && (!length || i == length - 1);
        path.push_back(c);
    }
    return length && !path.empty();
}
bool Valid(const InitData& i) {
    return i.memory.allocate && i.memory.deallocate && i.memory.allocate_texture &&
           i.memory.deallocate_texture && i.file.open && i.file.close && i.file.read_offset && i.file.size;
}
}

void ConfigureDiagnostics(std::string_view root) {
    const std::lock_guard lock(provenance_mutex);
    provenance_enabled.store(false,std::memory_order_relaxed);
    provenance.reset();
#ifdef __ANDROID__
    std::error_code error;
    const auto path=std::filesystem::path(root);
    if(!path.empty() && std::filesystem::is_regular_file(path/"diag-ps5-stage-timing",error) && !error) {
        try { provenance=std::make_unique<BoundedProvenance>(path,getpid()); }
        catch(const std::bad_alloc&) {}
    }
    provenance_enabled.store(bool(provenance),std::memory_order_relaxed);
#endif
}

bool IsSymbol(std::string_view symbol) {
#if defined(LSX4_PS5_DESKTOP_PATH)
    if (symbol.size() == ExactNidBytes) {
        static constexpr auto index = MakeExactNidIndex(Symbols);
        return index.Find(symbol) != index.NotFound || symbol == "eBTreZ84JFY";
    }
#endif
    return std::find(Symbols.begin(), Symbols.end(), symbol) != Symbols.end() || symbol == "eBTreZ84JFY";
}
bool Dispatch(std::string_view symbol, std::span<const std::uint64_t> a,
              std::uint64_t& result, const GuestAccess& access) {
    if (!IsSymbol(symbol)) return false;
    const auto error = [&](std::int32_t e) { result = static_cast<std::uint64_t>(static_cast<std::int64_t>(e)); };
    error(Invalid);
    if (a.size() < 4 || !access.read || !access.write || !access.writable || !access.call) return true;
    const bool init_ex = symbol == Symbols[1];
    if (symbol == Symbols[0] || init_ex) {
        InitData init{}; result = init_ex ? static_cast<std::uint64_t>(static_cast<std::int64_t>(Invalid)) : 0;
        if (init_ex) {
            InitDataEx ex{};
            if (!access.read(a[0], &ex, sizeof(ex)) || ex.size < sizeof(ex) || !access.writable(a[1], 8)) return true;
            init.memory = ex.memory; init.file = ex.file; init.event = ex.event;
            init.auto_start = ex.auto_start; init.framebuffers = ex.framebuffers; init.language = ex.language;
        } else if (!access.read(a[0], &init, sizeof(init))) return true;
        if (!Valid(init)) { Trace("invalid-init-callbacks"); return true; }
        auto player = std::make_shared<Player>(access, init);
        auto& r = Players(); std::uint64_t token;
        { std::lock_guard lock(r.mutex); token = r.next++; r.players.emplace(token, player); }
        if (init_ex && !access.write(a[1], &token, sizeof(token))) {
            std::lock_guard lock(r.mutex); r.players.erase(token); error(Invalid); return true;
        }
        result = init_ex ? 0 : token; Trace("init", token, init.framebuffers);
        if (provenance_enabled.load(std::memory_order_relaxed))
            Trace("init-event", init.event.callback, init.event.object);
        return true;
    }
    if (symbol == "eBTreZ84JFY") { error(Unsupported); return true; }
    std::shared_ptr<Player> p;
    { auto& r = Players(); std::lock_guard lock(r.mutex);
      if (auto it = r.players.find(a[0]); it != r.players.end()) p = it->second; }
    const bool boolean = symbol == Symbols[20] || symbol == Symbols[21] ||
                         symbol == Symbols[22] || symbol == Symbols[23] || symbol == Symbols[24];
    if (boolean) result = 0;
    if (!p) return true;



    if (symbol == Symbols[23]) { result = p->active_snapshot.load(); return true; }
    std::unique_lock lock(p->mutex, std::try_to_lock);
    if (!lock.owns_lock() || p->busy || p->closed) {
        if((symbol==Symbols[20] || symbol==Symbols[21]) && provenance_enabled.load(std::memory_order_relaxed)) {
            const auto n=p->video_contentions.fetch_add(1,std::memory_order_relaxed)+1u;
            if(ProbeSample(n))Trace("video-lock-busy",n,0);
        }
        if (symbol == Symbols[24]) result = p->time_snapshot.load();
        else if (!boolean) error(Failed);
        return true;
    }
    p->busy = true;
    struct Busy { bool& b; bool active{true}; ~Busy() { if (active) b = false; } } busy{p->busy};
    if (symbol == Symbols[26]) {
        { auto& r = Players(); std::lock_guard registry_lock(r.mutex); r.players.erase(a[0]); }
        p->Close(); result = 0; Trace("close", a[0]);
    } else if (symbol == Symbols[2]) {
        PostInitData post{};
        if (p->format) error(Failed);
        else if (a[1] && !access.read(a[1], &post, sizeof(post))) error(Invalid);
        else if (post.video_type > 1 || post.audio_type != 0) error(Unsupported);
        else { p->software2 = post.video_type == 1; result = 0; }
    } else if (symbol == Symbols[3] || symbol == Symbols[4]) {
        std::string path; SourceDetails details{}; bool ok;
        if (symbol == Symbols[4]) {
            ok = a[1] == 0 && access.read(a[2], &details, sizeof(details)) && details.length &&
                 ReadPath(access, details.path, path, details.length);
        } else ok = ReadPath(access, a[1], path);
        if (ok) { error(p->Open(path, details.type));
            if (!result && p->init.auto_start) error(p->Start()); }
    } else if (symbol == Symbols[5]) {
        error(p->format ? static_cast<int>(p->format->nb_streams) : Failed);
    } else if (symbol == Symbols[6] || symbol == Symbols[7]) {
        if (p->format && a[1] < p->format->nb_streams) {
            StreamInfoEx info{}; p->Info(a[1], info);
            if (provenance_enabled.load(std::memory_order_relaxed) && ++p->stream_probes <= 8u) {
                Trace("stream-info", info.type, info.duration);
                if (info.type == 1) {
                    Trace("stream-extent", info.details.video.base.width, info.details.video.base.height);
                    Trace("stream-pitch", info.details.video.pitch, 0);
                }
            }
            if (symbol == Symbols[7]) error(access.write(a[2], &info, sizeof(info)) ? 0 : Invalid);
            else { StreamInfo old{}; old.type = info.type; old.duration = info.duration;
                std::memcpy(&old.details, &info.details, sizeof(old.details));
                error(access.write(a[2], &old, sizeof(old)) ? 0 : Invalid); }
        }
    } else if (symbol == Symbols[8] || symbol == Symbols[9]) {
        error(a[1] <= UINT32_MAX ? p->Enable(a[1], symbol == Symbols[9]) : Invalid);
    } else if (symbol == Symbols[10]) { error(Unsupported);
    } else if (symbol == Symbols[11] || symbol == Symbols[12]) {
        std::array<std::uint64_t, 2> start{};
        if (symbol == Symbols[12] && a[1] &&
            (!access.read(a[1], &start, sizeof(start)) || start[0] < sizeof(start))) error(Invalid);
        else error(p->Start(start[1]));
    } else if (symbol == Symbols[13]) {
        p->ClearDecode(); p->events.emplace_back(1, 0); result = 0;
    } else if (symbol == Symbols[14] || symbol == Symbols[15]) {
        if (p->playing) {
            if (symbol == Symbols[14] && !p->paused) { p->paused = true; p->pause_clock = Clock::now(); }
            if (symbol == Symbols[15]) {
                if (p->paused) { p->paused_time += Clock::now() - p->pause_clock; p->paused = false; }
                p->seek_video_frame_pending = false;
            }
            if(provenance_enabled.load(std::memory_order_relaxed))
                Trace(symbol==Symbols[14]?"pause-request":"resume-request",p->Time(),p->frames);
            p->events.emplace_back(p->paused ? 4 : 3, 0); result = 0;
        }
    } else if (symbol == Symbols[16]) {



        error(a[1] <= 1 ? 0 : Unsupported);
    } else if (symbol == Symbols[17]) { error(Unsupported);
    } else if (symbol == Symbols[18]) { p->loop = a[1] != 0; result = 0;
    } else if (symbol == Symbols[19]) { error(a[1] == 100 ? 0 : Unsupported);
    } else if (symbol == Symbols[20] || symbol == Symbols[21] || symbol == Symbols[22]) {
        const auto bytes = symbol == Symbols[21] ? sizeof(FrameInfoEx) : sizeof(FrameInfo);
        FrameInfoEx frame{};
        const bool writable=access.writable(a[1], bytes);
        const bool probe=(symbol!=Symbols[22]) && provenance_enabled.load(std::memory_order_relaxed);
        if(probe) {
            ++p->video_requests;
            if(ProbeSample(p->video_requests))Trace("video-request",p->video_requests,writable?1:0);
        }
        if (writable && p->Frame(symbol != Symbols[22], frame)) {
            if (symbol == Symbols[21]) result = access.write(a[1], &frame, sizeof(frame));
            else { FrameInfo old{}; old.data = frame.data; old.timestamp = frame.timestamp;
                std::memcpy(&old.details, &frame.details, sizeof(old.details));
                result = access.write(a[1], &old, sizeof(old)); }
        }
        if(probe && ProbeSample(p->video_requests))Trace("video-result",p->video_requests,result);
    } else if (symbol == Symbols[23]) { p->EndIfDrained(); result = p->playing;
    } else if (symbol == Symbols[24]) { result = p->Time();
    } else if (symbol == Symbols[25]) {
        error(p->Jump(a[1])); if (!result) p->events.emplace_back(0x20, -2140536669);
    }
    p->time_snapshot.store(p->Time());
    p->busy = false; busy.active = false; lock.unlock();
    p->Events();
    return true;
}
void Reset() {
    std::unordered_map<std::uint64_t, std::shared_ptr<Player>> old;
    { auto& r = Players(); std::lock_guard lock(r.mutex); old.swap(r.players); }

    old.clear();
}
}
