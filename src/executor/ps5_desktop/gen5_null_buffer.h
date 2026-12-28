#pragma once

#include "gen5_compute_recompiler.h"
#include <algorithm>

namespace Lsx4::Ps5Desktop {





inline bool IsGen5ReadOnlyNullBuffer(const Gen5BufferBinding& buffer) {
    return buffer.descriptor_dword_count == 4u &&
           buffer.guest_address == 0u && buffer.read &&
           !buffer.written && !buffer.atomic &&
           std::all_of(buffer.descriptor.begin(), buffer.descriptor.end(),
                       [](std::uint32_t word) { return word == 0u; });
}

}
