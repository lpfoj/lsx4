// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstdint>
#include <span>
#include <string>
#include <vector>

namespace Lsx4::Ps5Desktop {


bool OptimizeGen5SpirvCandidate(std::span<const std::uint32_t> original,
    std::vector<std::uint32_t>& output, std::string& error);


bool OptimizeGen5ComputeSpirvCandidate(std::span<const std::uint32_t> original,
    std::vector<std::uint32_t>& output, std::string& error);

bool ShrinkGen5SpirvArraysCandidate(std::span<const std::uint32_t> original,
    std::vector<std::uint32_t>& output, std::uint64_t& bytes_before,
    std::uint64_t& bytes_after, std::string& error);
}
