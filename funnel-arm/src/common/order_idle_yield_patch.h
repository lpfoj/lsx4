// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <algorithm>
#include <array>
#include <atomic>
#include <cstdint>
#include <optional>
#include <span>
#include <string_view>

namespace MemoryPatcher {

// Exact CUSA00785 01.00 empty-task callback. The original worker calls this
// only after a failed task scan and resets its counter after useful work.
// It excludes the main thread and yields only after 1801 empty scans.
// Opt-in: retain every scan/publication, but yield after16 misses. The matching
// HLE call can request a short host sleep; no task/result/queue state is changed.
inline constexpr std::size_t OrderIdleOffset = 0x8908f0;
inline constexpr std::size_t OrderIdleReturnOffset = 0x890918;
inline constexpr std::size_t OrderIdleLoopOffset = 0x20a670;
inline constexpr unsigned OrderIdleScans = 16;
inline constexpr unsigned OrderIdleSleepUs = 100;
inline std::atomic<std::uintptr_t> order_idle_yield_verified_return{};

template <std::size_t N>
constexpr auto OrderIdleHex(const char (&hex)[N]) {
    static_assert(N % 2 == 1);
    std::array<std::uint8_t, (N-1)/2> result{};
    const auto n = [](char c) { return c <= '9' ? c-'0' : c-'a'+10; };
    for (std::size_t i=0; i<result.size(); ++i)
        result[i] = (n(hex[2*i]) << 4) | n(hex[2*i+1]);
    return result;
}
inline constexpr auto OrderIdleOriginal = OrderIdleHex(
    "554889e553504889fb48813b09070000721de8f9076500488d0d9ae0dd00483b0174"
    "0ce87806650048c703000000004883c4085b5dc3662e0f1f840000000000");
inline constexpr auto OrderIdleLoopOriginal = OrderIdleHex(
    "48c745d000000000837b1800750e488b43304883b8c0000000007e304c89f7e8bcfb"
    "ffff85c075d8488b83d00100004885c074d4488b4dd04883f9ff740748ffc148894d"
    "d04c89ffffd0ebbc");

inline auto PrepareOrderIdleYieldPatch(std::string_view title, std::string_view app,
    std::string_view content, std::span<const std::uint8_t> image)
    -> std::optional<std::array<std::uint8_t, OrderIdleOriginal.size()>> {
    if (title != "CUSA00785" || app != "01.00" || content != "01.00")
        return std::nullopt;
    const auto matches = [&](std::size_t at, const auto& bytes) {
        return at <= image.size() && bytes.size() <= image.size()-at &&
               std::equal(bytes.begin(), bytes.end(), image.begin()+at);
    };
    auto patch = OrderIdleOriginal;
    for (unsigned i=0; i<4; ++i)
        patch[12+i] = static_cast<std::uint8_t>(OrderIdleScans >> (i*8));
    if (!matches(OrderIdleLoopOffset, OrderIdleLoopOriginal) ||
        !(matches(OrderIdleOffset, OrderIdleOriginal) || matches(OrderIdleOffset, patch)))
        return std::nullopt;
    return patch;
}

inline bool OrderIdleYieldCanSleep(std::uintptr_t verified_return, int context_result,
    std::uint64_t actual_return, std::string_view context, std::string_view thread_name) {
    // Never accept the diagnostic history fallback, a guessed stack, another
    // title/callback, or the main thread. The guard is published only after the
    // complete code-signature check AND successful pre-entry patch.
    return verified_return != 0 && context_result == 0 &&
           actual_return == verified_return && context == "<current-hle-boundary>" &&
           thread_name == "Task Kernel";
}
} // namespace MemoryPatcher
