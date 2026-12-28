// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <cstdint>
#include <new>
#include <unordered_map>

namespace Lsx4::Ps5Desktop {

struct AgcPrecedingTargetExtent {
    std::uint32_t width{};
    std::uint32_t height{};
};




class AgcPrecedingTargetIndex {
public:
    bool InsertFirst(const std::uint64_t address,
                     const std::uint32_t width,
                     const std::uint32_t height) {
        try {
            first_.try_emplace(address, AgcPrecedingTargetExtent{width, height});
            return true;
        } catch (const std::bad_alloc&) {

            return false;
        }
    }

    const AgcPrecedingTargetExtent* Find(const std::uint64_t address) const {
        const auto found = first_.find(address);
        return found == first_.end() ? nullptr : &found->second;
    }

private:
    std::unordered_map<std::uint64_t, AgcPrecedingTargetExtent> first_;
};

}
