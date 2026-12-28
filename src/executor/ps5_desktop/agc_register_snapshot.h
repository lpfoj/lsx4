// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <cstdio>
#include <cstdint>
#include <string_view>

namespace Lsx4::Ps5Desktop {




template<class Registers>
bool WriteAgcRegisterBankSnapshot(std::FILE* stream, std::string_view bank,
                                  const Registers& registers) {
    const auto limit = bank == "cx" ? 0x400u : bank == "sh" ? 0x300u
        : bank == "uc" ? 0x4000u : 0u;
    if (stream == nullptr || limit == 0u) return false;
    for (std::uint32_t index = 0; index < limit; ++index) {
        const auto found = registers.find(index);
        if (found == registers.end()) continue;
        if (std::fprintf(stream, "%.*s %08x %08x\n", static_cast<int>(bank.size()),
                         bank.data(), index, found->second) < 0) return false;
    }
    return std::ferror(stream) == 0;
}

}
