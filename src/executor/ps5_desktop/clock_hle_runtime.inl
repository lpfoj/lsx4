// SPDX-License-Identifier: GPL-2.0-or-later
#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)
bool TryGuestDirectClockOperation(const std::string_view symbol,
    const Lsx4::Translation::HleBridgeRequest& request, std::uint64_t& result) {
    static constexpr std::array<std::string_view, 4> names{
        "QBi7HCK03hw", "lLMT9vJAck0", "ejekcaNQNq0", "n88vx3C5nW8"};
    static constexpr auto index = Lsx4::Ps5Desktop::MakeExactNidIndex(names);
    const auto at = index.Find(symbol);
    if (at == index.NotFound) return false;
    static std::array<std::atomic<bool>, 4> logged{};
    auto& seen = logged[at];
    if (!seen.load(std::memory_order_relaxed) && !seen.exchange(true))
        __android_log_print(ANDROID_LOG_INFO, "LSX4-PS5-FEX",
            "direct-clock-hle nid=%.*s original-clock=1 fresh-write=1",
            static_cast<int>(symbol.size()), symbol.data());
    if (symbol == "QBi7HCK03hw" ||
        symbol == "lLMT9vJAck0") {
        const auto clock_id =
            static_cast<std::int32_t>(request.integer_arguments[0]);
        const auto destination = request.integer_arguments[1];
        std::array<std::int64_t, 2> value{};
        if (clock_id == 0 || symbol == "lLMT9vJAck0") {
            const auto now =
                std::chrono::system_clock::now().time_since_epoch();
            const auto nanoseconds =
                std::chrono::duration_cast<std::chrono::nanoseconds>(
                    now).count();
            value[0] = nanoseconds / INT64_C(1000000000);
            value[1] = nanoseconds % INT64_C(1000000000);
        } else {
            const auto nanoseconds =
                std::chrono::duration_cast<std::chrono::nanoseconds>(
                    std::chrono::steady_clock::now() -
                    g_ps5_process_start).count();
            value[0] = nanoseconds / INT64_C(1000000000);
            value[1] = nanoseconds % INT64_C(1000000000);
        }
        result = TryWriteGuestBytes(
                     destination, value.data(), sizeof(value))
            ? 0
            : OrbisError(UINT32_C(0x80020016));
        return true;
    }
    if (symbol == "ejekcaNQNq0" ||
        symbol == "n88vx3C5nW8") {
        const auto destination = request.integer_arguments[0];
        const auto now =
            std::chrono::system_clock::now().time_since_epoch();
        const auto microseconds =
            std::chrono::duration_cast<std::chrono::microseconds>(
                now).count();
        const std::array<std::int64_t, 2> value{
            microseconds / INT64_C(1000000),
            microseconds % INT64_C(1000000)};
        const bool wrote_time =
            destination == 0 ||
            TryWriteGuestBytes(
                destination, value.data(), sizeof(value));
        // sceKernelGettimeofday(timeval*) has ONE argument. Only POSIX
        // gettimeofday(timeval*, timezone*) owns RSI. Reading a leftover RSI
        // here corrupted live MethodInfo::methodPointer in Sons of Sparta.
        const auto timezone = symbol == "n88vx3C5nW8"
            ? request.integer_arguments[1] : 0;
        const std::uint64_t zero{};
        const bool wrote_timezone =
            timezone == 0 ||
            TryWriteGuestBytes(timezone, &zero, sizeof(zero));
        result = wrote_time && wrote_timezone
            ? 0
            : (symbol == "n88vx3C5nW8"
                   ? std::numeric_limits<std::uint64_t>::max()
                   : OrbisError(UINT32_C(0x80020016)));
        return true;
    }
    return false;
}
#endif
