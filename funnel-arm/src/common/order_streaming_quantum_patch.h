// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <algorithm>
#include <array>
#include <cstdint>
#include <optional>
#include <span>
#include <string_view>

namespace MemoryPatcher {

// CUSA00785 1.00: the three-queue streaming loop resets its empty count on
// every timed rotation. Translated checks can exceed its tiny time slice and
// prevent it from reaching its ORIGINAL blocking WaitSema after three empties.
// This opt-in increases ONLY that fairness quantum, not clocks or wait semantics.
// On the verified legacy 19.2MHz/shift6 counter domain, multiplier15 produces
// 1.041667ms instead of 15.625ns. Busy queues still rotate; all queue operations,
// empty-count resets, semaphore tokens, branch targets and memory ordering stay.
// A preemption >quantum can still cause another scan: no claim of bounded latency.
inline constexpr std::size_t OrderStreamingOffset = 0x7eda80;
inline constexpr std::size_t OrderStreamingWaitOffset = 0x7ed7e0;
inline constexpr std::size_t OrderStreamingFrequencyOffset = 0x7ed50e;
inline constexpr std::uint32_t OrderStreamingMultiplier = 15;

template <std::size_t N>
constexpr auto OrderStreamingHex(const char (&hex)[N]) {
    static_assert(N % 2 == 1);
    std::array<std::uint8_t, (N - 1) / 2> bytes{};
    const auto nibble = [](char c) { return c <= '9' ? c - '0' : c - 'a' + 10; };
    for (std::size_t i = 0; i < bytes.size(); ++i)
        bytes[i] = (nibble(hex[i * 2]) << 4) | nibble(hex[i * 2 + 1]);
    return bytes;
}

inline constexpr auto OrderStreamingOriginal = OrderStreamingHex(
    "0f3148c1e2204809c2482b5424484869c240420f0031d248f7359aaaf0004885c048"
    "8b742450743248ffc64889f048b9abaaaaaaaaaaaaaa48f7e148d1ea488d04524829c6"
    "0f3148c1e2204809c2488954244831c048894424404869deb00200004c8dbc1cc0050000"
    "6683bc1cc405000000755c4c6bf6384e8bac34f80d00004d85ed755548ffc64889f048"
    "b9abaaaaaaaaaaaaaa48f7e148d1ea488d04524829c648897424500f3148c1e2204809c2"
    "4889542448488b44244048ffc04883f8030f85d8fcffffe924040000");
inline constexpr auto OrderStreamingWaitOriginal = OrderStreamingHex(
    "488b5c2438488bbb40030000be0100000031d2e8583d6f00");
inline constexpr auto OrderStreamingFrequencyOriginal = OrderStreamingHex(
    "e82d426f004889051eb0f000");
static_assert(OrderStreamingOriginal.size() == 204);

inline std::optional<std::array<std::uint8_t, 204>> PrepareOrderStreamingQuantumPatch(
    std::string_view title, std::string_view app, std::string_view content,
    std::span<const std::uint8_t> image, std::uint64_t raw_frequency,
    bool fex_selected, bool architectural_domain, bool identity_clock) {
    // Deliberately fail closed outside the counter domain verified on Vivo.
    if (title != "CUSA00785" || app != "01.00" || content != "01.00" ||
        raw_frequency != 19'200'000 || !fex_selected || architectural_domain || !identity_clock)
        return std::nullopt;
    const auto matches = [&](std::size_t at, const auto& bytes) {
        return at <= image.size() && bytes.size() <= image.size() - at &&
               std::equal(bytes.begin(), bytes.end(), image.begin() + at);
    };
    auto patch = OrderStreamingOriginal;
    for (unsigned i = 0; i < 4; ++i)
        patch[17 + i] = static_cast<std::uint8_t>(OrderStreamingMultiplier >> (8 * i));
    if (!matches(OrderStreamingFrequencyOffset, OrderStreamingFrequencyOriginal) ||
        !matches(OrderStreamingWaitOffset, OrderStreamingWaitOriginal) ||
        !(matches(OrderStreamingOffset, OrderStreamingOriginal) ||
          matches(OrderStreamingOffset, patch)))
        return std::nullopt;
    return patch;
}

} // namespace MemoryPatcher
