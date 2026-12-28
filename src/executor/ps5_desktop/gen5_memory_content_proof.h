// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <cstddef>
#include <cstdint>
namespace Lsx4::Ps5Desktop {




struct Gen5MemoryContentProof {
    std::uint64_t session{}, address{}, physical{}, size{};
    const void* expected{};
    const void* gpu_gate{};
    std::uint64_t gpu_version{};
    std::uint64_t cpu_clean_epoch{};
    bool cpu_all_protected{};
    std::uint64_t captured_version{};
    const void* captured_source{};
};
}
#endif
