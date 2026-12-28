// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "exact_nid_index.h"
#include <utility>

namespace Lsx4::Ps5Desktop {
enum class Gen5AgcHleRoute : std::uint8_t {
    None, PatchCountContext, PatchCountShader, PatchCountUconfig,
    ShRegisterRange, EventWrite, AcquireMem, WaitRegMem, ReleaseMem,
    IndirectContext, IndirectShader, IndirectUconfig, PatchWaitAddress,
    WriteData, DrawIndex, DrawAuto, PopMarker, Count
};
inline constexpr std::pair<std::string_view, Gen5AgcHleRoute> Gen5AgcHleRoutes[]{
    {"d-6uF9sZDIU", Gen5AgcHleRoute::PatchCountContext},
    {"z2duB-hHQSM", Gen5AgcHleRoute::PatchCountShader},
    {"vRoArM9zaIk", Gen5AgcHleRoute::PatchCountUconfig},
    {"n2fD4A+pb+g", Gen5AgcHleRoute::ShRegisterRange},
    {"aJf+j5yntiU", Gen5AgcHleRoute::EventWrite},
    {"57labkp+rSQ", Gen5AgcHleRoute::AcquireMem},
    {"VmW0Tdpy420", Gen5AgcHleRoute::WaitRegMem},
    {"wr23dPKyWc0", Gen5AgcHleRoute::ReleaseMem},
    {"ZvwO9euwYzc", Gen5AgcHleRoute::IndirectContext},
    {"-HOOCn0JY48", Gen5AgcHleRoute::IndirectShader},
    {"hvUfkUIQcOE", Gen5AgcHleRoute::IndirectUconfig},
    {"3KDcnM3lrcU", Gen5AgcHleRoute::PatchWaitAddress},
    {"eZ4+17OQz4Q", Gen5AgcHleRoute::WriteData},
    {"i1jyy49AjXU", Gen5AgcHleRoute::WriteData},
    {"q88lQ+GP5Yk", Gen5AgcHleRoute::DrawIndex},
    {"Yw0jKSqop+E", Gen5AgcHleRoute::DrawAuto},
    {"H7uZqCoNuWk", Gen5AgcHleRoute::PopMarker},
};
inline constexpr auto Gen5AgcHleIndex = MakeExactNidIndex(Gen5AgcHleRoutes);
constexpr Gen5AgcHleRoute ClassifyGen5AgcHle(std::string_view symbol) noexcept {
    const auto at = Gen5AgcHleIndex.Find(symbol);
    return at == Gen5AgcHleIndex.NotFound ? Gen5AgcHleRoute::None : Gen5AgcHleRoutes[at].second;
}
}
#endif
