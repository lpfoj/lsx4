// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "executor/fex_backend_abi_v3.h"
#include <cstdint>
#include <string_view>

namespace Lsx4::Ps5Desktop {



constexpr std::uint32_t Gen5FexGeometryFlags(std::string_view title,
        bool explicitly_selected, std::uint32_t block_linking,
        std::uint32_t block_size) noexcept {
    if (!explicitly_selected || title != "PPSA28997" ||
        block_linking != 1u || block_size > 2u) return 0u;
    const auto size_flag = block_size == 0u ? LSX4_FEX_CONFIG_MAXINST_256_AB
        : block_size == 1u ? LSX4_FEX_CONFIG_MAXINST_512_AB : 0u;
    return LSX4_FEX_CONFIG_EXACT_MULTIBLOCK_AB | size_flag;
}
}
#endif
