// Explicit bounded PS5 diagnostic; never changes synchronization semantics.
class Ps5WaitProbe {
public:
    Ps5WaitProbe(const std::string_view symbol,
                 const Lsx4::Translation::HleBridgeRequest& request,
                 const std::uint64_t& result)
        : symbol_(symbol), request_(request), result_(result) {
#ifdef __ANDROID__
        static const bool enabled = access(
            "/data/user/0/app.lsx4.android/files/lsx4-home/diag-ps5-waits", F_OK) == 0;
        if (!enabled) return;
        enabled_ = true;
        (void)TryReadGuestBytes(request_.guest_stack, &caller_, sizeof(caller_));
        // libc allocation broadcasts can precede all game waits by thousands
        // of calls. Bound each NID independently so they cannot exhaust the
        // budget and hide a subsequent blocked guest cohort.
        static std::mutex budget_mutex;
        static std::unordered_map<std::string, std::uint32_t> per_symbol;
        {
            const std::lock_guard lock{budget_mutex};
            auto& count = per_symbol[std::string{symbol_}];
            if (count++ >= 64) return;
        }
        static std::atomic<std::uint32_t> tickets{};
        ticket_ = tickets.fetch_add(1, std::memory_order_relaxed);
        if (ticket_ >= 1024) return;
        active_ = true;
        Write("enter");
#endif
    }
    ~Ps5WaitProbe() { if (active_) Write("leave"); }
    void StillBlocked(const std::uint32_t waiting, const std::uint32_t pending) const {
#ifdef __ANDROID__
        if (!enabled_ || pending != 0u || ++blocked_polls_ != 100u) return;
        // Late blocked cohorts must remain observable after the startup enter/leave
        // budget is exhausted. Separate bounded read-only records, no synthetic wake.
        static std::atomic<std::uint32_t> blocked_records{};
        const auto record = blocked_records.fetch_add(1u, std::memory_order_relaxed);
        if (record >= 128u) return;
        Write("blocked", 100000u + record, waiting, pending);
#endif
    }
private:
    void Write(const char* stage, const std::uint32_t override_ticket = UINT32_MAX,
               const std::uint32_t waiting = 0u, const std::uint32_t pending = 0u) const {
#ifdef __ANDROID__
        static std::mutex output_mutex;
        const std::lock_guard lock{output_mutex};
        auto* file = std::fopen(
            "/data/user/0/app.lsx4.android/files/lsx4-home/ps5-wait-probe.log", "a");
        if (file == nullptr) return;
        std::fprintf(file,
            "ticket=%u tid=%ld stage=%s symbol=%.*s caller=%llx stack=%llx "
            "args=%llx,%llx,%llx,%llx,%llx,%llx result=%llx waiting=%u pending=%u\n",
            override_ticket == UINT32_MAX ? ticket_ : override_ticket,
            static_cast<long>(syscall(SYS_gettid)), stage,
            static_cast<int>(symbol_.size()), symbol_.data(),
            static_cast<unsigned long long>(caller_),
            static_cast<unsigned long long>(request_.guest_stack),
            static_cast<unsigned long long>(request_.integer_arguments[0]),
            static_cast<unsigned long long>(request_.integer_arguments[1]),
            static_cast<unsigned long long>(request_.integer_arguments[2]),
            static_cast<unsigned long long>(request_.integer_arguments[3]),
            static_cast<unsigned long long>(request_.integer_arguments[4]),
            static_cast<unsigned long long>(request_.integer_arguments[5]),
            static_cast<unsigned long long>(result_), waiting, pending);
        std::fclose(file);
#endif
    }
    std::string_view symbol_;
    const Lsx4::Translation::HleBridgeRequest& request_;
    const std::uint64_t& result_;
    std::uint64_t caller_{};
    std::uint32_t ticket_{};
    bool active_{};
    bool enabled_{};
    mutable std::uint32_t blocked_polls_{};
};
