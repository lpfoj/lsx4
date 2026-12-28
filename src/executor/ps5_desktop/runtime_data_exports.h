// SPDX-FileCopyrightText: Copyright 2026 LSX4 Project
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <limits>
#include <utility>
#include "ps5_desktop/nextgen_loader.h"

namespace Lsx4::Ps5Desktop {



inline bool AppendScopedRuntimeDataExport(
    std::vector<Funnel::Ps5Desktop::LoadedSymbol>& output,
    const Funnel::Ps5Desktop::LoadedSymbol& owned) {
    using namespace Funnel::Ps5Desktop;
    const char* provider{};
    std::uint64_t expected_size{};
    if (owned.name == "f7uOxY9mM1U") { provider = "libkernel"; expected_size = 16; }
    else if (owned.name == "djxxOmW6-aw") { provider = "libkernel"; expected_size = 8; }
    else if (owned.name == "P330P3dFF68") { provider = "libc"; expected_size = 4; }
    else if (owned.name == "ZT4ODD2Ts9o") { provider = "LibcInternal"; expected_size = 4; }
    else return false;
    if (owned.address == 0 || owned.size != expected_size ||
        owned.address > std::numeric_limits<std::uint64_t>::max() - owned.size) {
        return false;
    }
    const std::string canonical{provider};
    const bool has_alias = canonical == "LibcInternal";
    for (int module_alias = 0; module_alias <= int(has_alias); ++module_alias) {
        for (int library_alias = 0; library_alias <= int(has_alias); ++library_alias) {
            auto copy = owned;
            copy.kind = LoaderImportData;
            copy.scope = {module_alias ? "libSceLibcInternal" : canonical,
                          library_alias ? "libSceLibcInternal" : canonical, 0x0101, 1};
            output.push_back(std::move(copy));
        }
    }
    return true;
}
}
