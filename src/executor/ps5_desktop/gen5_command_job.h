// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_suspend_point.h"
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <optional>
#include <vector>

namespace Lsx4::Ps5Desktop {


struct Gen5CommandJob {
    enum class Kind : std::uint8_t { Dcb, SuspendGraphics };
    Kind kind{Kind::Dcb};
    std::uint64_t address{}, admission_generation{};
    std::uint32_t queue{};
    std::vector<std::uint32_t> words;
    Gen5SuspendPoint::Owner suspend_point;
    std::size_t Bytes() const noexcept { return words.size() * sizeof(std::uint32_t); }
    std::optional<bool> Read(std::uint64_t at, void* output, std::size_t size) const noexcept {
        if (!size || !output || at > UINT64_MAX - size || address > UINT64_MAX - Bytes())
            return false;
        if (at >= address + Bytes() || address >= at + size) return std::nullopt;

        if (at < address || at - address > Bytes() || size > Bytes() - (at - address))
            return false;
        std::memcpy(output, reinterpret_cast<const std::uint8_t*>(words.data()) + (at - address), size);
        return true;
    }
    void ObserveWrite(std::uint64_t at, const void* data, std::size_t size) noexcept {
        if (!data || !size || at > UINT64_MAX - size || address > UINT64_MAX - Bytes()) return;
        const auto first = std::max(address, at), last = std::min(address + Bytes(), at + size);
        if (first < last) std::memmove(reinterpret_cast<std::uint8_t*>(words.data()) + first - address,
            static_cast<const std::uint8_t*>(data) + first - at, last - first);
    }
};




inline thread_local Gen5CommandJob* g_active_gen5_command_job{};
inline std::uint64_t Gen5CommandAdmissionGeneration() noexcept {
    return g_active_gen5_command_job ? g_active_gen5_command_job->admission_generation : 0;
}
inline bool Gen5CommandAdmitsOwner(std::uint64_t owner) noexcept {
    const auto ceiling = Gen5CommandAdmissionGeneration();
    return !ceiling || (owner && owner <= ceiling);
}
class Gen5CommandJobScope {
    Gen5CommandJob* previous_;
public:
    explicit Gen5CommandJobScope(Gen5CommandJob& job) noexcept
        : previous_{g_active_gen5_command_job} { g_active_gen5_command_job = &job; }
    ~Gen5CommandJobScope() { g_active_gen5_command_job = previous_; }
    Gen5CommandJobScope(const Gen5CommandJobScope&) = delete;
};
}
#endif
