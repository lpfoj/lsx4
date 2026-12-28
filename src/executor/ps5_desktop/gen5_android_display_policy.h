// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <cstdint>
#include <string_view>
namespace Lsx4::Ps5Desktop {



constexpr std::int32_t Gen5AndroidDisplayClass(std::int32_t original,
        std::string_view title, bool handheld_display_selected) noexcept {
    return handheld_display_selected && (title == "PPSA28997" || title == "PPSA21564") && original == 2 ? 1 : original;
}





constexpr std::int32_t Gen5AndroidSessionDisplayClass(std::int32_t original,
        std::string_view configured_title, std::string_view active_title,
        bool handheld_display_selected) noexcept {
    if (!handheld_display_selected || (active_title != "PPSA28997" && active_title != "PPSA21564") ||
        (!configured_title.empty() && configured_title != "LOCAL" &&
         configured_title != active_title)) {
        return original;
    }
    return Gen5AndroidDisplayClass(original, active_title, true);
}
}
#endif
