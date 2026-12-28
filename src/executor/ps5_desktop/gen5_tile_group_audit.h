// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_tile_pass_batch.h"

namespace Lsx4::Ps5Desktop {
struct Gen5TileGroupObservation {
    bool selected{};
    unsigned reason{}, difference=128;
    std::uint64_t before{},after{};
    bool next_known{},next_ready{},next_secondary{},next_standalone{},next_lazy{};
    std::uint32_t next_width{},next_height{};



};
struct Gen5TileGroupAudit {
    static constexpr std::uint64_t Limit=1024;
    std::uint64_t groups{};
    template<class Resolve>
    Gen5TileGroupObservation Observe(bool selected,const Gen5TilePassDraw& first,
            std::span<const VkCommandBuffer> logical,std::size_t count,Resolve&& resolve) noexcept {
        if (!selected || groups==Limit) return {};
        ++groups;
        Gen5TileGroupObservation out;out.selected=true;
        std::size_t start{};
        while (start<logical.size() && resolve(logical[start])!=&first) ++start;
        if (start==logical.size() || !count || count>logical.size()-start) {out.reason=5;return out;}
        const auto end=start+count;
        if (end==logical.size()) return out;
        const auto* next=resolve(logical[end]);
        out.next_known=next!=nullptr;
        if(next) {
            out.next_ready=next->Ready();out.next_secondary=bool(next->secondary);
            out.next_standalone=bool(next->standalone);out.next_lazy=next->lazy;
            out.next_width=next->width;out.next_height=next->height;
        }
        if (!next || !next->Ready()) {out.reason=1;return out;}
        for (unsigned word=0;word<first.key.size();++word) if (first.key[word]!=next->key[word]) {
            out.difference=word;out.before=first.key[word];out.after=next->key[word];break;
        }

        out.reason=next->shader_order_prefix?2:out.difference<128?3:
            count==Gen5DeferredDrawLimit?4:5;
        return out;
    }
};
}
#endif
