// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <cstdint>
#include <span>

namespace Lsx4::Ps5Desktop {


struct ScalarAddressRootSample {
    std::uint32_t user_data_index{};
    std::uint64_t address{}, mapping_base{}, mapping_bytes{}, owner{};
    std::uint32_t protection{};
    bool readable{};
    std::array<std::uint32_t, 16> words{};
};
struct ScalarAddressDiagnostic {
    std::array<ScalarAddressRootSample, 32> roots{};
    std::uint32_t root_count{};
};
template <typename Reader>
ScalarAddressDiagnostic CaptureScalarAddressRoots(std::span<const std::uint32_t> user_data,
                                                  Reader&& read_complete) {
    ScalarAddressDiagnostic result{};
    const auto count = user_data.size() < 64 ? user_data.size() : 64;
    for (std::size_t i = 0; i + 1 < count; i += 2) {
        auto& root = result.roots[result.root_count++];
        root.user_data_index = static_cast<std::uint32_t>(i);
        root.address = std::uint64_t(user_data[i]) | (std::uint64_t(user_data[i + 1]) << 32);

        if (!root.address || root.address > ((UINT64_C(1) << 48) - 64)) continue;
        root.readable = read_complete(root.address, root);
        if (!root.readable) root.words.fill(0);
    }
    return result;
}
}
