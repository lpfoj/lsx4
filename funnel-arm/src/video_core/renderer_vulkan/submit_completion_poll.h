// SPDX-FileCopyrightText: Copyright 2026 LSX4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <cstdint>

namespace Vulkan {

class SubmitCompletionPoll {
public:
    static constexpr std::uint32_t MaxUnpolledSubmits = 8;

    bool ShouldRefresh(bool enabled, bool timeline, bool serialized) noexcept {
        if (!enabled || !timeline || serialized || ++unpolled >= MaxUnpolledSubmits) {
            unpolled = 0;
            ++refreshes;
            return true;
        }
        ++cached;
        return false;
    }

    std::uint64_t Refreshes() const noexcept { return refreshes; }
    std::uint64_t Cached() const noexcept { return cached; }

private:
    std::uint32_t unpolled{};
    std::uint64_t refreshes{};
    std::uint64_t cached{};
};

} // namespace Vulkan
