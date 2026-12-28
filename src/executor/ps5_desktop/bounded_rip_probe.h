// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include "../dynamic_translation/bounded_rip_probe_spec.h"

#include <charconv>
#include <cstdio>
#include <cstdint>
#include <string>
#include <string_view>

namespace Lsx4::Ps5Desktop {


inline bool ReadBoundedRipProbeSpec(const char* path, std::string& result) {
    auto* file = std::fopen(path, "rb");
    if (file == nullptr) return false;
    char bytes[1025]{};
    const auto size = std::fread(bytes, 1, sizeof(bytes), file);
    const bool complete = !std::ferror(file) && size < sizeof(bytes) && std::feof(file);
    std::fclose(file);
    if (!complete || size == 0) return false;
    std::vector<Executor::Jit::Diagnostics::RipProbeEntry> entries;
    if (!Executor::Jit::Diagnostics::ParseRipProbeSpec({bytes, size}, entries)) return false;
    result.assign(bytes, size);
    return true;
}

}
