// SPDX-License-Identifier: GPL-2.0-or-later


#include "executor/ps5_desktop/gen5_r8_microtile.h"
extern "C" __attribute__((noinline)) void R8ForwardAccess(
        const std::uint8_t* cpu_source,std::uint8_t* mapped_destination,std::size_t stride) {
    Lsx4::Ps5Desktop::Gen5R8MicrotileToLinear(cpu_source,mapped_destination,stride);
}
extern "C" __attribute__((noinline)) void R8ReverseAccess(
        const std::uint8_t* mapped_source,std::uint8_t* cpu_destination,std::size_t stride) {
    Lsx4::Ps5Desktop::Gen5R8MicrotileToTiled(mapped_source,cpu_destination,stride);
}
