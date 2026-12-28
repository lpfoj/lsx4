// SPDX-License-Identifier: GPL-2.0-or-later
// PS5 AudioOut2 ABI reference: 85876388, libAudio.cpp/libAudio2.cpp.
// Independent bounded lifecycle implementation. Guest pointers are never host
// pointers; output handles are published only after their exact guest write.
// Included only by the PS5 runtime, not registered with PS4/FEX.

struct Audio2ContextParam {
    std::uint32_t max_ports, max_objects, guaranteed_objects, queue_depth;
    std::uint32_t grains, flags, reserved[10];
};
struct Audio2PortParam {
    std::uint16_t type, pad;
    std::uint32_t format, rate, flags;
    std::uint64_t user;
    std::uint32_t reserved[10];
};
struct Audio2Attribute {
    std::uint32_t id, reserved;
    std::uint64_t value, size;
};
struct Audio2PortState {
    std::uint16_t output;
    std::uint8_t channels, pad;
    std::int16_t volume;
    std::uint16_t reroute;
    std::uint32_t flags, pad2;
    std::uint64_t reserved[6];
};
struct Audio2SpeakerInfo {
    std::uint8_t type, pad;
    std::int16_t pad2;
    std::uint32_t available, flags, pad3;
    std::int16_t angles[16][2];
};
static_assert(sizeof(Audio2ContextParam) == 64);
static_assert(sizeof(Audio2PortParam) == 64);
static_assert(sizeof(Audio2Attribute) == 24);
static_assert(sizeof(Audio2PortState) == 64);
static_assert(sizeof(Audio2SpeakerInfo) == 80);

constexpr auto Audio2Invalid = UINT32_C(0x80268001);
constexpr auto Audio2NotReady = UINT32_C(0x80268008);
constexpr auto Audio2Full = UINT32_C(0x80268012);
struct Audio2Context {
    Audio2ContextParam param{};
    std::uint32_t queued{};
    std::uint64_t updated_us{};
    bool closing{};
    std::mutex mutex;
};
struct Audio2Port {
    std::uint64_t context{}, pcm{}, sequence{};
    Audio2PortParam param{};
    Lsx4::Ps5Desktop::Ps5AudioPortHandle host;
    std::mutex mutex;
    bool closing{};
};
struct Audio2Runtime {
    std::mutex mutex;
    // Monotonic handles are not reset: stale session handles cannot alias a
    // new live object, including after destroy/recreate within one process.
    std::uint64_t next{1};
    std::unordered_map<std::uint64_t, std::shared_ptr<Audio2Context>> contexts;
    std::unordered_map<std::uint64_t, std::shared_ptr<Audio2Port>> ports;
    std::unordered_set<std::uint64_t> users;
};
Audio2Runtime g_audio2;

std::uint64_t Audio2NowUs() {
    return std::chrono::duration_cast<std::chrono::microseconds>(
        std::chrono::steady_clock::now().time_since_epoch()).count();
}
std::uint64_t Audio2Period(const Audio2Context& context) {
    return std::max<std::uint64_t>(1000,
        UINT64_C(1000000) * context.param.grains / 48000);
}
void Audio2Advance(Audio2Context& context, std::uint64_t now) {
    if (now < context.updated_us) return;
    if (context.queued == 0) { context.updated_us = now; return; }
    const auto period = Audio2Period(context);
    const auto drained = std::min<std::uint64_t>(context.queued,
        (now - context.updated_us) / period);
    context.queued -= static_cast<std::uint32_t>(drained);
    context.updated_us += drained * period;
    if (context.queued == 0) context.updated_us = now;
}
bool Audio2Normalize(Audio2ContextParam& param) {
    if (param.max_ports == 0) param.max_ports = 256;
    if (param.queue_depth == 0) param.queue_depth = 4;
    if (param.grains == 0) param.grains = 512;
    // Logical mixer objects are independent of the physical PCM port pool.
    // Native callers request 512 objects with 20 ports. No object array is
    // allocated here; only the separately bounded workspace consumes memory.
    return param.max_ports <= 256 &&
        param.guaranteed_objects <= param.max_objects &&
        param.queue_depth <= 64 && param.grains <= 8192;
}
std::uint64_t Audio2MemorySize(const Audio2ContextParam& param) {
    return UINT64_C(0x10000) + UINT64_C(0x590) * param.queue_depth;
}
std::uint32_t Audio2Channels(const Audio2PortParam& param) {
    const auto channels = (param.format >> 8) & 0xffu;
    return channels == 0 ? 2 : channels;
}
bool Audio2WriteQueue(std::uint64_t queued_address, std::uint32_t queued,
                     std::uint64_t available_address, std::uint32_t available) {
    // Check both spans before publishing either; retain the mapping lock for
    // validation and publication so concurrent unmap cannot split the record.
    std::lock_guard lock{g_runtime.mutex};
    if ((queued_address != 0 && !HasAccessLocked(queued_address, 4, LSX4_PS5_GUEST_WRITE)) ||
        (available_address != 0 && !HasAccessLocked(available_address, 4, LSX4_PS5_GUEST_WRITE)))
        return false;
    if (queued_address != 0) std::memcpy(reinterpret_cast<void*>(queued_address), &queued, 4);
    if (available_address != 0) std::memcpy(reinterpret_cast<void*>(available_address), &available, 4);
    return true;
}
void Audio2Close(std::shared_ptr<Audio2Port> port) {
    std::lock_guard lock{port->mutex};
    port->closing = true;
    Lsx4::Ps5Desktop::ClosePs5AudioPort(port->host);
}
void ResetGuestAudioOut2() {
    // Caller has drained all guest executions, before unmapping guest memory.
    decltype(g_audio2.ports) ports;
    {
        std::lock_guard lock{g_audio2.mutex};
        for (auto& [handle, context] : g_audio2.contexts) {
            std::lock_guard context_lock{context->mutex};
            context->closing = true;
        }
        ports.swap(g_audio2.ports);
        g_audio2.contexts.clear();
        g_audio2.users.clear();
    }
    for (auto& [handle, port] : ports) Audio2Close(std::move(port));
}

bool TryGuestAudioOut2Operation(std::string_view symbol,
    const Lsx4::Translation::HleBridgeRequest& request, std::uint64_t& result) {
    const auto& a = request.integer_arguments;
    auto finish = [&](std::uint32_t error = 0) {
        result = error == 0 ? 0 : OrbisError(error);
#ifdef __ANDROID__
        static const bool diagnostic = access(
            "/data/user/0/app.lsx4.android/files/lsx4-home/diag-ps5-waits", F_OK) == 0;
        if (diagnostic) {
            static std::mutex output_mutex;
            static std::unordered_map<std::string, std::uint64_t> counts;
            const std::lock_guard lock{output_mutex};
            auto& count = counts[std::string{symbol}];
            ++count;
            if (count <= 4 || (count <= 65536 && (count & (count - 1)) == 0)) {
                if (auto* file = std::fopen(
                        "/data/user/0/app.lsx4.android/files/lsx4-home/"
                        "ps5-audio2-probe.log", "a")) {
                    std::fprintf(file,
                        "pid=%ld tid=%ld nid=%.*s count=%llu "
                        "args=%llx,%llx,%llx,%llx result=%llx\n",
                        static_cast<long>(getpid()), static_cast<long>(syscall(SYS_gettid)),
                        static_cast<int>(symbol.size()), symbol.data(),
                        static_cast<unsigned long long>(count),
                        static_cast<unsigned long long>(a[0]),
                        static_cast<unsigned long long>(a[1]),
                        static_cast<unsigned long long>(a[2]),
                        static_cast<unsigned long long>(a[3]),
                        static_cast<unsigned long long>(result));
                    std::fclose(file);
                }
            }
        }
#endif
        return true;
    };
    auto context_for = [&](std::uint64_t handle) {
        std::lock_guard lock{g_audio2.mutex};
        const auto it = g_audio2.contexts.find(handle);
        return it == g_audio2.contexts.end() ? std::shared_ptr<Audio2Context>{} : it->second;
    };
    auto port_for = [&](std::uint64_t handle) {
        std::lock_guard lock{g_audio2.mutex};
        const auto it = g_audio2.ports.find(handle);
        return it == g_audio2.ports.end() ? std::shared_ptr<Audio2Port>{} : it->second;
    };
    if (symbol == "g2tViFIohHE") return finish();
    if (symbol == "t5YrizufpQc") {
        const Audio2ContextParam param{256, 256, 0, 4, 512, 1, {}};
        return finish(TryWriteGuestBytes(a[0], &param, sizeof(param)) ? 0 : Audio2Invalid);
    }
    if (symbol == "pDmme7Bgm6E" || symbol == "0x6o1VVAYSY") {
        Audio2ContextParam param{};
        if (!TryReadGuestBytes(a[0], &param, sizeof(param)) || !Audio2Normalize(param))
            return finish(Audio2Invalid);
        const auto bytes = Audio2MemorySize(param);
        if (symbol == "pDmme7Bgm6E")
            return finish(TryWriteGuestU64(a[1], bytes) ? 0 : Audio2Invalid);
        if (a[1] == 0 || a[2] < bytes) return finish(Audio2Invalid);
        // Validate the complete workspace, not just the first byte. It remains
        // caller-owned; this implementation does not dereference/store it later.
        std::vector<std::uint8_t> workspace(static_cast<std::size_t>(bytes));
        if (!TryReadGuestBytes(a[1], workspace.data(), workspace.size()))
            return finish(Audio2Invalid);
        auto context = std::make_shared<Audio2Context>();
        context->param = param; context->updated_us = Audio2NowUs();
        std::lock_guard lock{g_audio2.mutex};
        if (g_audio2.contexts.size() >= 16) return finish(Audio2Full);
        const auto handle = g_audio2.next++;
        if (!TryWriteGuestU64(a[3], handle)) return finish(Audio2Invalid);
        g_audio2.contexts.emplace(handle, std::move(context));
        std::fprintf(stderr, "PS5_AUDIO2 context=%llu grains=%u depth=%u workspace=%llu\n",
            static_cast<unsigned long long>(handle), param.grains, param.queue_depth,
            static_cast<unsigned long long>(bytes));
        return finish();
    }
    if (symbol == "xywYcRB7nbQ") {
        std::lock_guard lock{g_audio2.mutex};
        if (g_audio2.users.size() >= 1024) return finish(Audio2Full);
        const auto handle = g_audio2.next++;
        if (!TryWriteGuestU64(a[1], handle)) return finish(Audio2Invalid);
        g_audio2.users.insert(handle); return finish();
    }
    if (symbol == "IaZXJ9M79uo") {
        std::lock_guard lock{g_audio2.mutex};
        return finish(g_audio2.users.erase(a[0]) ? 0 : Audio2Invalid);
    }
    if (symbol == "on6ZH7Abo10") {
        std::vector<std::shared_ptr<Audio2Port>> retiring;
        {
            std::lock_guard lock{g_audio2.mutex};
            const auto it = g_audio2.contexts.find(a[0]);
            if (it == g_audio2.contexts.end()) return finish(Audio2Invalid);
            { std::lock_guard context_lock{it->second->mutex}; it->second->closing = true; }
            g_audio2.contexts.erase(it);
            for (auto p = g_audio2.ports.begin(); p != g_audio2.ports.end();) {
                if (p->second->context == a[0]) {
                    retiring.push_back(p->second); p = g_audio2.ports.erase(p);
                } else ++p;
            }
        }
        for (auto& port : retiring) Audio2Close(std::move(port));
        return finish();
    }
    if (symbol == "JK2wamZPzwM") {
        auto context = context_for(a[0]);
        Audio2PortParam param{};
        if (!context || !TryReadGuestBytes(a[1], &param, sizeof(param))) return finish(Audio2Invalid);
        const auto channels = Audio2Channels(param);
        const auto type = param.format & 0x7fu;
        const auto object = (param.type & 0xff00u) == 0x0100u;
        if ((channels != 1 && channels != 2 && channels != 8) || type > 1 ||
            param.rate != 48000 || (param.type & 0xffu) > 6 ||
            ((param.type & 0xff00u) != 0 && !object)) return finish(Audio2Invalid);
        std::uint32_t grains{};
        { std::lock_guard lock{context->mutex};
          if (context->closing) return finish(Audio2Invalid); grains = context->param.grains; }
        auto port = std::make_shared<Audio2Port>();
        port->param = param; port->context = a[0];
        const auto format = type == 0 ? (channels == 1 ? 3 : channels == 2 ? 4 :
            (param.format & 0x80) ? 7 : 5) : (channels == 1 ? 0 : channels == 2 ? 1 :
            (param.format & 0x80) ? 6 : 2);
        // Object ports retain PCM and cadence, but spatial synthesis is not
        // claimed here. Conventional PCM ports share the existing host mixer.
        if ((param.type & 0xff00u) == 0) {
            constexpr std::int32_t port_types[]{0, 1, 2, 4, 3, 127, 10};
            port->host = Lsx4::Ps5Desktop::OpenPs5AudioPort({grains, param.rate,
                format, channels, type == 0 ? 4u : 2u, port_types[param.type & 0xffu]});
        }
        std::uint32_t error{};
        std::uint64_t handle{};
        {
            std::lock_guard lock{g_audio2.mutex};
            const auto live = g_audio2.contexts.find(a[0]);
            if (live == g_audio2.contexts.end() || live->second != context) error = Audio2Invalid;
            else {
                const auto count = std::count_if(g_audio2.ports.begin(), g_audio2.ports.end(),
                    [&](const auto& p) {
                        return p.second->context == a[0] &&
                            (((p.second->param.type & 0xff00u) == 0x0100u) == object);
                    });
                // Separate ABI capacities: logical object ports must not consume
                // conventional PCM slots. Keep an independent host safety budget.
                const auto capacity = object ? context->param.max_objects : context->param.max_ports;
                if (count >= capacity || g_audio2.ports.size() >= 1024) error = Audio2Full;
                else if (param.user != 0 && !g_audio2.users.contains(param.user)) error = Audio2Invalid;
                else {
                    handle = g_audio2.next++;
                    if (!TryWriteGuestU64(a[2], handle)) error = Audio2Invalid;
                    else g_audio2.ports.emplace(handle, port);
                }
            }
        }
        if (error != 0) Audio2Close(std::move(port));
        else std::fprintf(stderr, "PS5_AUDIO2 port=%llu context=%llu type=%x format=%x rate=%u host=%d\n",
            static_cast<unsigned long long>(handle), static_cast<unsigned long long>(a[0]),
            param.type, param.format, param.rate, port->host ? 1 : 0);
        return finish(error);
    }
    if (symbol == "cd+Rtw+D1x8") {
        std::shared_ptr<Audio2Port> port;
        { std::lock_guard lock{g_audio2.mutex};
          const auto it = g_audio2.ports.find(a[0]);
          if (it == g_audio2.ports.end()) return finish(Audio2Invalid);
          port = it->second; g_audio2.ports.erase(it); }
        Audio2Close(std::move(port)); return finish();
    }
    if (symbol == "gatEUKG+Ea4") {
        const auto port = port_for(a[0]);
        if (!port) return finish(Audio2Invalid);
        std::lock_guard lock{port->mutex};
        if (port->closing) return finish(Audio2Invalid);
        const Audio2PortState state{1, static_cast<std::uint8_t>(Audio2Channels(port->param)),
            0, 127, 0, 0, 0, {}};
        return finish(TryWriteGuestBytes(a[1], &state, sizeof(state)) ? 0 : Audio2Invalid);
    }
    if (symbol == "8XTArSPyWHk") {
        const auto port = port_for(a[0]);
        if (!port || a[2] > 64) return finish(Audio2Invalid);
        std::vector<Audio2Attribute> attributes(static_cast<std::size_t>(a[2]));
        if (!attributes.empty() && !TryReadGuestBytes(a[1], attributes.data(),
                attributes.size() * sizeof(Audio2Attribute))) return finish(Audio2Invalid);
        std::uint64_t pcm{}; bool has_pcm{};
        for (const auto& attr : attributes) {
            if (attr.id == 0) {
                if (attr.size < 8 || !TryReadGuestBytes(attr.value, &pcm, sizeof(pcm)))
                    return finish(Audio2Invalid);
                has_pcm = true;
            }
            // Position/volume/object metadata are preserved by the caller;
            // matching the reference, this stereo PCM path consumes only attribute0.
        }
        std::lock_guard lock{port->mutex};
        if (port->closing) return finish(Audio2Invalid);
        if (has_pcm) port->pcm = pcm;
        return finish();
    }
    if (symbol == "PE2zHMqLSHs" || symbol == "R7d0F1g2qsU" || symbol == "aII9h5nli9U" ||
        symbol == "4dq2rblWlg0") {
        const auto context = context_for(a[0]);
        if (!context) return finish(Audio2Invalid);
        if (symbol == "4dq2rblWlg0") return finish(a[2] == 0 ? 0 : Audio2Invalid);
        for (;;) {
            std::unique_lock lock{context->mutex};
            if (context->closing || g_runtime.shutdown_requested.load(std::memory_order_acquire))
                return finish(Audio2Invalid);
            Audio2Advance(*context, Audio2NowUs());
            if (symbol == "PE2zHMqLSHs") return finish();
            if (symbol == "R7d0F1g2qsU") {
                const auto available = context->param.queue_depth - context->queued;
                if (!Audio2WriteQueue(a[1], context->queued, a[2], available)) return finish(Audio2Invalid);
                return finish();
            }
            if (context->queued < context->param.queue_depth) {
                if (context->queued == 0) context->updated_us = Audio2NowUs();
                ++context->queued;
                lock.unlock();
                std::vector<std::shared_ptr<Audio2Port>> ports;
                { std::lock_guard runtime_lock{g_audio2.mutex};
                  for (const auto& [handle, port] : g_audio2.ports)
                      if (port->context == a[0]) ports.push_back(port); }
                for (auto& port : ports) {
                    std::lock_guard port_lock{port->mutex};
                    if (!port->closing && port->pcm != 0 && port->host)
                        (void)Lsx4::Ps5Desktop::QueuePs5AudioBuffer(port->host,
                            port->pcm, 1.0f, ++port->sequence, &TryReadGuestBytes);
                }
                return finish();
            }
            if (a[1] == 0) return finish(Audio2NotReady);
            const auto wait = Audio2Period(*context);
            lock.unlock();
            std::this_thread::sleep_for(std::chrono::microseconds(wait));
        }
    }
    if (symbol == "DImz2Ft9E2g") {
        Audio2SpeakerInfo info{}; info.available = 3;
        info.angles[0][0] = -30; info.angles[1][0] = 30;
        return finish(TryWriteGuestBytes(a[0], &info, sizeof(info)) ? 0 : Audio2Invalid);
    }
    if (symbol == "bkBN+CMLwRc") {
        const std::array<std::uint64_t, 8> state{};
        return finish(TryWriteGuestBytes(a[0], state.data(), sizeof(state)) ? 0 : Audio2Invalid);
    }
    return false;
}
