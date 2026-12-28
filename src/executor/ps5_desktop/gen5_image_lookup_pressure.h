// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <cstddef>
namespace Lsx4::Ps5Desktop {




template<class Retired, class Colors, class Depth, class Relieve>
bool Gen5EnsureImageLookupCredits(Retired& retired, Colors& colors, Depth& depth,
        std::size_t bytes,Relieve&& relieve) noexcept {
    if (!bytes || bytes>retired.BudgetLimit()) return false;
    unsigned publications{};
    while (!retired.HasReservationCredits(bytes)) {


        if (retired.DropOneUnpinnedRetiredLookup()) continue;
        if (colors.DropOneUnpinnedRetiredLookup()) continue;
        if (depth.DropOneUnpinnedRetiredLookup()) continue;


        if(publications==256u || !relieve())return false;
        ++publications;
    }
    return true;
}
template<class Retired, class Colors, class Depth>
bool Gen5EnsureImageLookupCredits(Retired& retired, Colors& colors, Depth& depth,
        std::size_t bytes) noexcept {
    return Gen5EnsureImageLookupCredits(retired,colors,depth,bytes,[]()noexcept{return false;});
}
}
#endif
