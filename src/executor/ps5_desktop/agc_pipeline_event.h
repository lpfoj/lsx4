// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <cstdint>
#include <span>

namespace Lsx4::Ps5Desktop {




constexpr bool IsAgcPipelineOnlyEvent(std::span<const std::uint32_t> packet) {
    if (packet.size() != 2u || packet[0] != UINT32_C(0xc0004600)) return false;
    return packet[1] == 7u || packet[1] == 15u || packet[1] == 16u;
}

enum class AgcPipelineEventResult { LegacyPublication, Retired, Ordered, Failed };

template<class Order>
AgcPipelineEventResult ExecuteAgcPipelineOrderedEvent(bool selected, bool native_queue,
        std::span<const std::uint32_t> packet, Order&& order) {
    if (!selected || !native_queue || !IsAgcPipelineOnlyEvent(packet))
        return AgcPipelineEventResult::LegacyPublication;


    return order() ? AgcPipelineEventResult::Ordered : AgcPipelineEventResult::Failed;
}

template<class Retire>
AgcPipelineEventResult ExecuteAgcPipelineOnlyEvent(bool selected, bool native_queue,
        std::span<const std::uint32_t> packet, Retire&& retire) {
    if (!selected || !native_queue || !IsAgcPipelineOnlyEvent(packet))
        return AgcPipelineEventResult::LegacyPublication;


    return retire() ? AgcPipelineEventResult::Retired : AgcPipelineEventResult::Failed;
}
}
#endif
