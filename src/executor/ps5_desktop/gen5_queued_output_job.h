// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_queued_producer.h"
#include "gen5_gpu_output_publication.h"
#include "agc_htile_uniform.h"
#include <array>
#include <atomic>
#include <limits>
#include <vector>
#if defined(__ANDROID__)
#include <android/log.h>
#include <ctime>
#endif

namespace Lsx4::Ps5Desktop {


inline std::array<std::atomic<std::uint64_t>, 8> g_gen5_queued_commit_refusals{};





class Gen5QueuedOutputSource {
public:
    virtual ~Gen5QueuedOutputSource() = default;
    virtual std::size_t LinearBytes() const noexcept = 0;
    virtual std::size_t OwnedBytes() const noexcept = 0;
    using Consumer = bool (*)(void*, std::span<const std::uint8_t>) noexcept;
    virtual bool ConsumeAfterRetirement(void*, Consumer) noexcept = 0;
};





class Gen5QueuedBytesSource final : public Gen5QueuedOutputSource {
public:
    static std::shared_ptr<Gen5QueuedBytesSource> Create(std::shared_ptr<Gen5QueuedProducer> producer,
            std::vector<std::uint8_t> bytes) noexcept {
        return CreateBounded(std::move(producer),std::move(bytes),65536u);
    }



    static std::shared_ptr<Gen5QueuedBytesSource> CreateHtile(std::shared_ptr<Gen5QueuedProducer> producer,
            std::vector<std::uint8_t> bytes,std::uint32_t width,std::uint32_t height) noexcept {
        const auto expected=AgcHtileStorageBytes(width,height);
        if (!expected || bytes.size()!=expected) return {};
        return CreateBounded(std::move(producer),std::move(bytes),expected);
    }
private:
    static std::shared_ptr<Gen5QueuedBytesSource> CreateBounded(std::shared_ptr<Gen5QueuedProducer> producer,
            std::vector<std::uint8_t> bytes,std::size_t limit) noexcept {
        if (!producer || bytes.empty() || bytes.size() > limit ||
                bytes.capacity() > SIZE_MAX - sizeof(Gen5QueuedBytesSource) ||
                producer->OwnedBytes() > SIZE_MAX - sizeof(Gen5QueuedBytesSource) - bytes.capacity()) return {};
        try { return std::shared_ptr<Gen5QueuedBytesSource>(
            new Gen5QueuedBytesSource(std::move(producer), std::move(bytes))); }
        catch (const std::bad_alloc&) { return {}; }
    }
public:
    std::size_t LinearBytes() const noexcept override { return bytes_.size(); }
    std::size_t OwnedBytes() const noexcept override { return sizeof(*this) + bytes_.capacity() + producer_->OwnedBytes(); }
    bool ConsumeAfterRetirement(void* context, Consumer consumer) noexcept override {
        return consumer && producer_->AwaitRetirement() && consumer(context, bytes_);
    }
private:
    Gen5QueuedBytesSource(std::shared_ptr<Gen5QueuedProducer> producer,
            std::vector<std::uint8_t> bytes) noexcept : producer_(std::move(producer)), bytes_(std::move(bytes)) {}
    std::shared_ptr<Gen5QueuedProducer> producer_;
    const std::vector<std::uint8_t> bytes_;
};




template<class Readback>
class Gen5QueuedReadback final : public Gen5QueuedOutputSource {
public:
    static std::shared_ptr<Gen5QueuedReadback> Create(std::shared_ptr<Gen5QueuedProducer> producer,
            std::shared_ptr<Readback> readback, std::shared_ptr<const void> immutable_image_owner) noexcept {
        if (!producer || producer->OwnedBytes() > SIZE_MAX - sizeof(Gen5QueuedReadback)) return {};
        const auto overhead = sizeof(Gen5QueuedReadback) + producer->OwnedBytes();
        if (!readback || !immutable_image_owner ||
                !readback->LinearBytes() || !readback->OwnedBytes() ||
                readback->OwnedBytes() > SIZE_MAX - overhead) return {};
        try { return std::shared_ptr<Gen5QueuedReadback>(
            new Gen5QueuedReadback(std::move(producer), std::move(readback), std::move(immutable_image_owner))); }
        catch (const std::bad_alloc&) { return {}; }
    }
    std::size_t LinearBytes() const noexcept override { return linear_bytes_; }
    std::size_t OwnedBytes() const noexcept override {


        return owned_bytes_;
    }
    bool ConsumeAfterRetirement(void* context, Consumer consume) noexcept override {
        const std::lock_guard lock{mutex_};
        return consume && Activate() && readback_->ConsumeRetired(context, consume);
    }
    bool FreezeForDeviceClose() noexcept {
        const std::lock_guard lock{mutex_};
        if (device_closed_) return frozen_success_;
        if (!Activate()) {



            if (!producer_->RetireForDeviceCleanup()) return false;
            (void)readback_->FreezeForDeviceClose();
            immutable_image_owner_.reset();
            device_closed_ = true;
            return false;
        }
        const bool result = readback_->FreezeForDeviceClose();


        immutable_image_owner_.reset();
        device_closed_ = true;
        return frozen_success_ = result;
    }
    bool NativeObjectsClosed() noexcept {
        const std::lock_guard lock{mutex_};
        return device_closed_;
    }
private:
    Gen5QueuedReadback(std::shared_ptr<Gen5QueuedProducer> producer,
            std::shared_ptr<Readback> readback, std::shared_ptr<const void> immutable_image_owner) noexcept
        : producer_(std::move(producer)), readback_(std::move(readback)),
          immutable_image_owner_(std::move(immutable_image_owner)),
          linear_bytes_(readback_->LinearBytes()),
          owned_bytes_(sizeof(*this) + producer_->OwnedBytes() + readback_->OwnedBytes()) {}
    bool Activate() noexcept {
        if (activated_) return true;
        if (device_closed_) return false;
        return activated_ = producer_->AwaitRetirement() && readback_->ActivateAfterRetirement(true);
    }
    std::shared_ptr<Gen5QueuedProducer> producer_;
    std::shared_ptr<Readback> readback_;
    std::shared_ptr<const void> immutable_image_owner_;
    const std::size_t linear_bytes_, owned_bytes_;
    std::mutex mutex_;
    bool activated_{}, device_closed_{}, frozen_success_{};
};

template<class Coordinator, class CanonicalReceipt>
class Gen5QueuedOutputJob final : public Coordinator::Job {
public:
    static std::size_t EstimateOwnedBytes(const Gen5CanonicalImageUpdate& plan,
            const Gen5QueuedOutputSource& source,
            const std::shared_ptr<Gen5CanonicalPublicationWorkspace>& workspace={}) noexcept {
        constexpr auto max = std::numeric_limits<std::size_t>::max();
        const auto guest = plan.Geometry().guest_bytes, metadata = plan.MetadataBytes();
        const auto input = source.OwnedBytes();
        if (!guest || !input || source.LinearBytes() != plan.Geometry().linear_bytes ||
                guest > max - sizeof(Gen5GpuOutputPublication) ||
                metadata > max - sizeof(Gen5GpuOutputPublication) - guest) return 0;
        if(workspace&&!workspace->CanFit(guest))return 0;


        const auto publication = sizeof(Gen5GpuOutputPublication) + (workspace?0u:guest) + metadata;
        if (publication > max - sizeof(Gen5QueuedOutputJob) ||
                input > max - sizeof(Gen5QueuedOutputJob) - publication) return 0;
        return sizeof(Gen5QueuedOutputJob) + publication + input;
    }
    static std::shared_ptr<Gen5QueuedOutputJob> Create(
            std::shared_ptr<const Gen5CanonicalImageUpdate> plan,
            std::shared_ptr<const CanonicalReceipt> canonical,
            std::shared_ptr<Gen5QueuedOutputSource> source,
            Gen5CanonicalImageUpdate::Split split=nullptr,
            std::shared_ptr<Gen5CanonicalPublicationWorkspace> workspace={}) noexcept {
        if (!plan || !canonical || !source || !source->OwnedBytes() ||
                source->LinearBytes() != plan->Geometry().linear_bytes ||
                canonical->Range().bytes != plan->Geometry().guest_bytes) return {};
        const auto estimated = EstimateOwnedBytes(*plan,*source,workspace);
        if (!estimated) return {};
        try {
            auto job = std::shared_ptr<Gen5QueuedOutputJob>(new Gen5QueuedOutputJob);
            job->publication_ = Gen5GpuOutputPublication::Create(std::move(plan),std::move(workspace));
            if (!job->publication_) return {};
            const auto publication_bytes = job->publication_->OwnedBytes();
            constexpr auto max = std::numeric_limits<std::size_t>::max();
            if (publication_bytes > max - sizeof(*job) ||
                    source->OwnedBytes() > max - sizeof(*job) - publication_bytes) return {};
            job->bytes_ = sizeof(*job) + publication_bytes + source->OwnedBytes();
            if (job->bytes_ != estimated) return {};
            job->canonical_ = std::move(canonical);
            job->source_ = std::move(source);
            job->split_ = split;
            return job;
        } catch (const std::bad_alloc&) { return {}; }
    }
    std::size_t OwnedBytes() const noexcept override { return bytes_; }
    bool RetainsGpuVersionOnCpuRead() const noexcept override { return true; }
    void TrimCanonicalReadStorage() noexcept override {




        source_.reset();
        publication_->ReleaseMaterializedScratch();
        bytes_ = sizeof(*this) + publication_->OwnedBytes();
    }
    const void* ReplacementFamily() const noexcept override { return &family_; }
    int Describe(char* out, std::size_t size) const noexcept override {
        const auto& g = publication_->Geometry(); const auto r = canonical_->Range();
        return std::snprintf(out, size, "queued fam=%p range=%llx+%llu shape=%u/%ux%u/%u/%zu/%zu",
            static_cast<const void*>(&family_), (unsigned long long)r.address, (unsigned long long)r.bytes,
            g.mode, g.width, g.height, g.element_bytes, g.guest_bytes, g.linear_bytes);
    }

    bool FullySupersedesQueued(const typename Coordinator::Job& other) const noexcept override {
        if (other.ReplacementFamily() != ReplacementFamily()) return false;
        const auto& old = static_cast<const Gen5QueuedOutputJob&>(other);
        return canonical_->Range() == old.canonical_->Range() &&
            publication_->Geometry() == old.publication_->Geometry();
    }
    bool Publish(Gen5GpuOutputAuthority& gate) noexcept override {
        if (!source_ || gate.PhysicalRange() != canonical_->Range()) return false;
#if defined(__ANDROID__)

        struct Timing { std::uint64_t n{}, wait_ns{}, write_ns{}; };
        static std::array<Timing, 2> timing{}; static std::uint64_t total{};
        const auto now = [] { timespec t{}; clock_gettime(CLOCK_MONOTONIC, &t);
            return std::uint64_t(t.tv_sec) * 1000000000u + std::uint64_t(t.tv_nsec); };
        struct Context { Gen5QueuedOutputJob* job; Gen5GpuOutputAuthority* gate; std::uint64_t start, consumed; } context{this, &gate, now(), 0};
        const bool ok = source_->ConsumeAfterRetirement(&context,
            [](void* opaque, std::span<const std::uint8_t> bytes) noexcept {
                auto& c = *static_cast<Context*>(opaque);
                timespec t{}; clock_gettime(CLOCK_MONOTONIC, &t);
                c.consumed = std::uint64_t(t.tv_sec) * 1000000000u + std::uint64_t(t.tv_nsec);
                return c.job->publication_->MaterializeRetired(*c.gate, bytes,
                    [&](const Gen5CanonicalImageUpdate& plan,auto destination) noexcept {
                        return ReadCanonical(*c.job->canonical_,plan,destination);
                    },
                    [&](auto completed) noexcept { return c.job->canonical_->Write(completed); },
                    c.job->split_);
            });
        const auto end = now();
        auto& slot = timing[canonical_->Range().bytes <= 262144u ? 0 : 1];
        ++slot.n;
        if (context.consumed) { slot.wait_ns += context.consumed - context.start; slot.write_ns += end - context.consumed; }
        if (++total % 256u == 0u) {
            __android_log_print(ANDROID_LOG_INFO, "LSX4-PS5-GFX",
                "claude-publisher n=%llu small=%llu wait-ms=%llu write-ms=%llu large=%llu wait-ms=%llu write-ms=%llu",
                (unsigned long long)total, (unsigned long long)timing[0].n,
                (unsigned long long)(timing[0].wait_ns / 1000000u), (unsigned long long)(timing[0].write_ns / 1000000u),
                (unsigned long long)timing[1].n, (unsigned long long)(timing[1].wait_ns / 1000000u),
                (unsigned long long)(timing[1].write_ns / 1000000u));
            timing = {};
        }
        return ok;
#else
        struct Context { Gen5QueuedOutputJob* job; Gen5GpuOutputAuthority* gate; } context{this, &gate};
        return source_->ConsumeAfterRetirement(&context,
            [](void* opaque, std::span<const std::uint8_t> bytes) noexcept {
                auto& c = *static_cast<Context*>(opaque);
                return c.job->publication_->MaterializeRetired(*c.gate, bytes,
                    [&](const Gen5CanonicalImageUpdate& plan,auto destination) noexcept {
                        return ReadCanonical(*c.job->canonical_,plan,destination);
                    },
                    [&](auto completed) noexcept { return c.job->canonical_->Write(completed); },
                    c.job->split_);
            });
#endif
    }
private:
    template<class Receipt>
    static bool ReadCanonical(const Receipt& receipt,const Gen5CanonicalImageUpdate& plan,
            std::span<std::uint8_t> destination) noexcept {
        if constexpr (requires { receipt.ReadPreserved(plan,destination); })
            return receipt.ReadPreserved(plan,destination);
        else return receipt.Read(destination);
    }
    static inline const char family_{};
    Gen5QueuedOutputJob() = default;
    std::size_t bytes_{};
    std::unique_ptr<Gen5GpuOutputPublication> publication_;
    std::shared_ptr<const CanonicalReceipt> canonical_;
    std::shared_ptr<Gen5QueuedOutputSource> source_;
    Gen5CanonicalImageUpdate::Split split_{};
};
}
#endif
