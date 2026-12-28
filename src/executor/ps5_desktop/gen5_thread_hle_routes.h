// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "exact_nid_index.h"
#include <utility>

namespace Lsx4::Ps5Desktop {
enum class Gen5ThreadHleRoute : std::uint8_t { None, Mutex, Semaphore, Condition };
inline constexpr std::pair<std::string_view, Gen5ThreadHleRoute> Gen5ThreadHleRoutes[]{
    {"cmo1RIYva9o", Gen5ThreadHleRoute::Mutex},
    {"ttHNfU+qDBU", Gen5ThreadHleRoute::Mutex},
    {"2Of0f+3mhhE", Gen5ThreadHleRoute::Mutex},
    {"ltCfaGr2JGE", Gen5ThreadHleRoute::Mutex},
    {"9UK1vLZQft4", Gen5ThreadHleRoute::Mutex},
    {"7H0iTOciTLo", Gen5ThreadHleRoute::Mutex},
    {"upoVrzMHFeE", Gen5ThreadHleRoute::Mutex},
    {"K-jXhbt2gn4", Gen5ThreadHleRoute::Mutex},
    {"tn3VlD0hG60", Gen5ThreadHleRoute::Mutex},
    {"2Z+PpY6CaJg", Gen5ThreadHleRoute::Mutex},
    {"188x57JYp0g", Gen5ThreadHleRoute::Semaphore},
    {"Zxa0VhQVTsk", Gen5ThreadHleRoute::Semaphore},
    {"12wOHk8ywb0", Gen5ThreadHleRoute::Semaphore},
    {"4czppHBiriw", Gen5ThreadHleRoute::Semaphore},
    {"4DM06U2BNEY", Gen5ThreadHleRoute::Semaphore},
    {"R1Jvn8bSCW8", Gen5ThreadHleRoute::Semaphore},
    {"2Tb92quprl0", Gen5ThreadHleRoute::Condition},
    {"0TyVk4MSLt0", Gen5ThreadHleRoute::Condition},
    {"g+PZd2hiacg", Gen5ThreadHleRoute::Condition},
    {"RXXqi4CtF8w", Gen5ThreadHleRoute::Condition},
    {"WKAXJ4XBPQ4", Gen5ThreadHleRoute::Condition},
    {"BmMjYxmew1w", Gen5ThreadHleRoute::Condition},
    {"kDh-NfxgMtE", Gen5ThreadHleRoute::Condition},
    {"JGgj7Uvrl+A", Gen5ThreadHleRoute::Condition},
    {"Op8TBGY5KHg", Gen5ThreadHleRoute::Condition},
    {"27bAgiJmOh0", Gen5ThreadHleRoute::Condition},
    {"mkx2fVhNMsg", Gen5ThreadHleRoute::Condition},
    {"2MOy+rUfuhQ", Gen5ThreadHleRoute::Condition},
};
inline constexpr auto Gen5ThreadHleIndex = MakeExactNidIndex(Gen5ThreadHleRoutes);
constexpr Gen5ThreadHleRoute ClassifyGen5ThreadHle(std::string_view symbol) noexcept {
    const auto at = Gen5ThreadHleIndex.Find(symbol);
    return at == Gen5ThreadHleIndex.NotFound ? Gen5ThreadHleRoute::None : Gen5ThreadHleRoutes[at].second;
}
}
#endif
