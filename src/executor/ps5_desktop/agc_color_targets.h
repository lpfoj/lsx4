// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "agc_color_metadata.h"

namespace Lsx4::Ps5Desktop {
struct AgcColorTarget {
    std::uint64_t address{};
    std::uint32_t width{}, height{}, tile{}, format{}, number{}, order{}, blend{}, mask{};
    AgcColorMetadata metadata{};
};
struct AgcColorTargets {
    std::array<AgcColorTarget,8> slots{};
    std::uint32_t enabled{}, count{};
    bool present{}, valid{};
};
struct AgcColorMemoryRange {
    std::uint64_t address{}, bytes{};
    bool metadata{};
};




template<class Draw>
void DiscardUnwrittenAgcColorTarget(Draw& draw, std::uint32_t mrt_output_mask) {
    if (!draw.native_raster_domain || mrt_output_mask != 0u ||
        draw.color_metadata.mode != AgcColorMode::Normal) return;
    draw.target_address = 0;
    draw.target_width = draw.target_height = 0;
    draw.color_write_mask = 0;
    draw.color_metadata.mode = AgcColorMode::Disabled;
}


template<class StorageBytes>
bool PlanAgcColorMemory(const AgcColorTargets& colors, StorageBytes storage_bytes,
                       std::vector<AgcColorMemoryRange>& output) {
    if (!colors.valid || colors.count>8) return false;
    std::vector<AgcColorMemoryRange> next;
    const auto add=[&](std::uint64_t address,std::uint64_t bytes,bool metadata) {
        if (!address || !bytes || address>UINT64_MAX-bytes) return false;
        for (const auto& range:next)
            if (address<range.address+range.bytes && range.address<address+bytes) return false;
        next.push_back({address,bytes,metadata});return true;
    };
    for(unsigned slot=0;slot<colors.count;++slot) if(colors.enabled&(1u<<slot)) {
        const auto& color=colors.slots[slot];const auto bytes=storage_bytes(color);
        if (!bytes || bytes>0x20000000u || !add(color.address,bytes,false)) return false;
        if (color.metadata.dcc && (bytes%256u || !add(color.metadata.dcc_address,bytes/256u,true))) return false;
        if (color.metadata.cmask && !add(color.metadata.cmask_address,
                Gen5CmaskBytes(color.width,color.height),true)) return false;
    }
    output=std::move(next);return true;
}
template<class Read, class Has>
AgcColorTargets ReadAgcColorTargets(Read read, Has has) {
    AgcColorTargets out;
    out.present=true;
    if (!has(0x8eu)) return out;
    const auto masks=read(0x8eu);
    for (unsigned slot=0;slot<8;++slot) {
        const auto mask=(masks>>(slot*4u))&15u;
        if (!mask) continue;
        const auto base=slot*15u;
        for (auto reg:{0x318u+base,0x31cu+base,0x390u+slot,0x3b0u+slot,0x3b8u+slot,0x1e0u+slot})
            if (!has(reg)) return out;
        auto& target=out.slots[slot];
        const auto info=read(0x31cu+base), extent=read(0x3b0u+slot);
        target.address=(std::uint64_t(read(0x390u+slot)&255u)<<40u)|
            (std::uint64_t(read(0x318u+base))<<8u);
        target.width=((extent>>14u)&0x3fffu)+1;
        target.height=(extent&0x3fffu)+1;
        target.format=(info>>2u)&31u;target.number=(info>>8u)&7u;
        target.order=(info>>11u)&3u;target.tile=(read(0x3b8u+slot)>>14u)&31u;
        target.blend=read(0x1e0u+slot);target.mask=mask;
        if (!target.address || !target.format || target.width>8192 || target.height>8192) return out;
        target.metadata=ReadAgcColorMetadata(read,has,slot,target.width,target.height);
        out.enabled|=1u<<slot;out.count=slot+1;
    }
    out.valid=true;
    return out;
}
}
