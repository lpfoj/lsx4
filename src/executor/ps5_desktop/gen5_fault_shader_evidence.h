// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <atomic>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <span>
#include <string>

namespace Lsx4::Ps5Desktop {


inline bool DumpGen5FaultShaderPair(const std::filesystem::path& root,
    std::uint64_t owner, std::span<const std::uint32_t> vertex,
    std::span<const std::uint32_t> pixel, std::atomic<unsigned>& budget) {
    std::error_code error;
    if (root.empty() || !owner ||
        !std::filesystem::is_regular_file(root / "diag-ps5-agc-state-trace", error) ||
        error || vertex.empty() || pixel.empty() ||
        vertex.size() > 1048576u || pixel.size() > 1048576u) return false;
    const auto slot = budget.fetch_add(1u, std::memory_order_relaxed);
    if (slot >= 4u) return false;
    const auto parent = root / "ps5-fault-shader-dumps";
    std::filesystem::create_directories(parent, error);
    if (error) return false;
    const auto folder = parent / (std::to_string(owner) + "-" + std::to_string(slot));

    if (!std::filesystem::create_directory(folder, error) || error) return false;
    const auto save = [&](const char* name, std::span<const std::uint32_t> code) {
        std::ofstream stream(folder / name, std::ios::binary);
        stream.write(reinterpret_cast<const char*>(code.data()), code.size_bytes());
        stream.close();
        return !stream.fail();
    };
    return save("vertex.spv", vertex) && save("pixel.spv", pixel);
}
}
