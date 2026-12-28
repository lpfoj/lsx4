// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_htile_clear_upload.h"
#include "gen5_canonical_image_update.h"
#include <array>

namespace Lsx4::Ps5Desktop {




inline Gen5CanonicalImageUpdate::Shape Gen5QueuedHtileShape(
        std::uint32_t width, std::uint32_t height, std::size_t bytes) noexcept {
    constexpr std::size_t block = 32768u;
    if (!bytes || bytes != AgcHtileStorageBytes(width,height) || bytes % block) return {};
    return {0u,8192u,static_cast<std::uint32_t>(bytes/block),4u,bytes,bytes};
}






inline unsigned Gen5QueuedDepthClearMask(const AgcDepthAttachment& attachment,
        const AgcHtileUniform& htile, bool native,
        const std::array<std::uint32_t, 2>& tiles,
        const std::array<std::uint32_t, 2>& elements,
        const std::array<std::size_t, 2>& guest,
        const std::array<std::size_t, 2>& linear) {
    if (!attachment.active || !attachment.htile_address ||
            (!attachment.depth_address && !attachment.stencil_address)) return false;
    if ((attachment.depth_address && (tiles[0]!=attachment.depth_tile ||
            elements[0]!=(attachment.depth_format==1u?2u:attachment.depth_format==3u?4u:0u))) ||
            (attachment.stencil_address && (tiles[1]!=attachment.stencil_tile || elements[1]!=1u))) return false;
    unsigned mask{};
    for (unsigned plane=0; plane<2; ++plane) {
        const auto address=plane ? attachment.stencil_address : attachment.depth_address;
        if (!address) {
            if (elements[plane] || guest[plane] || linear[plane]) return false;
            continue;
        }
        if (address > UINT64_MAX-guest[plane] ||
                !Gen5HtileClearCanSkipDetile(tiles[plane], attachment.width, attachment.height,
                    elements[plane], native, guest[plane], linear[plane])) return false;
        if (plane ? htile.clear_stencil : htile.clear_depth) mask|=1u<<plane;
    }
    if (AgcDepthRangesOverlap(attachment.depth_address,guest[0],attachment.stencil_address,guest[1]) ||
        AgcDepthRangesOverlap(attachment.depth_address,guest[0],attachment.htile_address,
            AgcHtileStorageBytes(attachment.width,attachment.height)) ||
        AgcDepthRangesOverlap(attachment.stencil_address,guest[1],attachment.htile_address,
            AgcHtileStorageBytes(attachment.width,attachment.height))) return 0;
    return mask;
}
inline bool Gen5QueuedDepthFullyCleared(const AgcDepthAttachment& attachment,
        const AgcHtileUniform& htile, bool native,
        const std::array<std::uint32_t,2>& tiles,const std::array<std::uint32_t,2>& elements,
        const std::array<std::size_t,2>& guest,const std::array<std::size_t,2>& linear) {
    const unsigned present=(attachment.depth_address?1u:0u)|(attachment.stencil_address?2u:0u);
    return present && Gen5QueuedDepthClearMask(attachment,htile,native,tiles,elements,guest,linear)==present;
}
}
#endif
