// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstddef>

namespace Lsx4::Ps5Desktop {
#if defined(LSX4_PS5_DESKTOP_PATH)
inline constexpr std::size_t Gen5DeferredDrawLimit = 64;
#else
inline constexpr std::size_t Gen5DeferredDrawLimit = 16;
#endif
#if defined(LSX4_PS5_DESKTOP_PATH)


inline constexpr std::size_t Gen5DeferredDrawBytes = 384u * 1024u * 1024u;
#else
inline constexpr std::size_t Gen5DeferredDrawBytes = 128u * 1024u * 1024u;
#endif

template<class Program>
bool Gen5DrawHasHostOutputs(const Program& program) {
    for (const auto& b : program.buffers) if (b.written || b.atomic) return true;
    for (const auto& b : program.images) if (b.written || b.atomic) return true;
    for (const auto& b : program.addresses) if (b.written || b.atomic) return true;
    return false;
}

template<class Program>
bool Gen5CanDeferDrawRetirement(bool enabled, bool deferred_attachments,
        bool observation_requires_retirement, const Program& vertex, const Program& pixel) {


    return enabled && deferred_attachments && !observation_requires_retirement &&
        !Gen5DrawHasHostOutputs(vertex) && !Gen5DrawHasHostOutputs(pixel);
}

inline bool Gen5DeferredDrawFits(std::size_t count, std::size_t retained, std::size_t added
#if defined(LSX4_PS5_DESKTOP_PATH)
        , std::size_t active_limit = 16u
#endif
        ) {
#if defined(LSX4_PS5_DESKTOP_PATH)
    return active_limit && active_limit <= Gen5DeferredDrawLimit && count < active_limit &&
        retained <= Gen5DeferredDrawBytes && added <= Gen5DeferredDrawBytes - retained;
#else
    return count < Gen5DeferredDrawLimit && retained <= Gen5DeferredDrawBytes &&
        added <= Gen5DeferredDrawBytes - retained;
#endif
}
}
