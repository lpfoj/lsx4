// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <array>
#include <bit>
#include <cmath>
#include <cstdint>

namespace Lsx4::Ps5Desktop {


inline constexpr std::array<std::uint32_t, 23> AgcDepthRegisterOffsets{
    0u,2u,5u,7u,8u,9u,10u,11u,16u,17u,18u,19u,20u,21u,
    26u,27u,28u,29u,30u,0x200u,0x10bu,0x205u,0x2afu};
struct AgcDepthRegisters {
    std::array<std::uint32_t,23> words{};
    std::uint32_t present{};
    std::array<std::uint32_t,2> reference{};
    bool reference_complete{};
};
template<class Read,class Has>
AgcDepthRegisters ReadAgcDepthRegisters(Read read,Has has) {
    AgcDepthRegisters result;
    for (unsigned i=0;i<AgcDepthRegisterOffsets.size();++i) {
        const auto offset=AgcDepthRegisterOffsets[i];
        if (has(offset)) { result.words[i]=read(offset); result.present|=1u<<i; }
    }
    result.reference_complete=has(0x10cu)&&has(0x10du);
    result.reference={read(0x10cu),read(0x10du)};
    return result;
}
struct AgcStencilFace {

    std::uint32_t fail{},pass{},depth_fail{},compare{7},compare_mask{},write_mask{},reference{};
};
struct AgcDepthAttachment {
    std::uint64_t depth_address{},stencil_address{},htile_address{};
    std::uint32_t width{},height{},depth_format{},depth_tile{},stencil_tile{};
    std::uint32_t depth_compare{7};
    bool active{},depth_test{},depth_write{},stencil_test{};
    AgcStencilFace front{},back{};
};
inline bool DecodeAgcStencilOperation(std::uint32_t op,std::uint32_t test,
    std::uint32_t value,std::uint32_t& result) {
    switch(op) {
    case 0: result=0;return true;
    case 1: result=1;return true;
    case 2: if(test!=255u)return false;result=2;return true;
    case 3: result=2;return true;
    case 4: if(value!=test)return false;result=2;return true;
    case 5: if(value!=1u)return false;result=3;return true;
    case 6: if(value!=1u)return false;result=4;return true;
    case 7: result=5;return true;
    case 8: if(value!=1u)return false;result=6;return true;
    case 9: if(value!=1u)return false;result=7;return true;
    default:return false;
    }
}



inline const char* DecodeAgcDepthAttachment(const AgcDepthRegisters& regs,
                                          AgcDepthAttachment& output,
                                          bool preserve_inert = false) {
    const auto has=[&](unsigned index){return (regs.present&(1u<<index))!=0;};
    const auto get=[&](unsigned index){return regs.words[index];};
    if (!has(19)) return "depth-control-missing";
    const auto control=get(19),render=get(0);
    if (control&0xc0000000u) return "depth-conditional-color-write";
    const auto z=get(8)&3u;
    const bool stencil=(get(9)&1u)!=0;
    const bool stencil_clear=(render&2u)!=0;
    AgcDepthAttachment result;




    if (stencil_clear && (!stencil || !has(6))) return "stencil-clear-plane-state";
    if (stencil_clear && (get(1)&0x02000000u)) return "stencil-clear-read-only";
    if (!z&&!stencil) { output=result;return nullptr; }
    if (!has(0)||!has(1)) return "depth-render-view-missing";
    if (render&0x100du) return "depth-clear-copy-decompress";
    const auto view=get(1);
    const auto first=(view&0x7ffu)|(((view>>11u)&3u)<<11u);
    const auto last=((view>>13u)&0x7ffu)|(((view>>30u)&3u)<<11u);
    if (first!=last||first||((view>>26u)&15u)) return "depth-layer-mip";
    result.depth_test=!stencil_clear&&z&&(control&2u);
    result.depth_write=result.depth_test&&(control&4u)&&!(view&0x01000000u);
    result.depth_compare=stencil_clear?7u:(control>>4u)&7u;
    bool needed=result.depth_test&&(result.depth_write||result.depth_compare!=7u);
    if (stencil_clear) {
        result.front=result.back=AgcStencilFace{
            .fail=2u,.pass=2u,.depth_fail=2u,.compare=7u,
            .compare_mask=255u,.write_mask=255u,.reference=get(6)&255u};
        result.stencil_test=true;
        needed=true;
    } else if (stencil&&(control&1u)) {
        if (!has(20)||!regs.reference_complete) return "stencil-state-missing";
        bool stencil_needed{};
        for (unsigned i=0;i<2;++i) {
            const bool back=i&&(control&0x80u);
            const auto ref=regs.reference[back?1:0];
            auto& face=i?result.back:result.front;
            face.reference=ref&255u;face.compare_mask=(ref>>8u)&255u;
            face.write_mask=(view&0x02000000u)?0u:(ref>>16u)&255u;
            face.compare=(control>>(back?20u:8u))&7u;
            const auto operations=(get(20)>>(back?12u:0u))&0xfffu;
            stencil_needed|=face.compare!=7u||(face.write_mask&&operations);
            if (!DecodeAgcStencilOperation(operations&15u,face.reference,ref>>24u,face.fail)||
                !DecodeAgcStencilOperation((operations>>4u)&15u,face.reference,ref>>24u,face.pass)||
                !DecodeAgcStencilOperation((operations>>8u)&15u,face.reference,ref>>24u,face.depth_fail))
                return "stencil-operation-unrepresentable";
        }
        result.stencil_test=stencil_needed;
        needed|=stencil_needed;
    }
    if (control&8u) return "depth-bounds-contract";
    if (!needed && !preserve_inert) { output={};return nullptr; }
    if (!has(3)||!has(21)) return "depth-surface-state-missing";
    if ((get(8)&12u)||z==2u) return "depth-format-samples";
    if (get(21)&0x1800u) return "depth-bias-contract";
    result.depth_format=z;result.depth_tile=(get(8)>>4u)&31u;
    result.stencil_tile=(get(9)>>4u)&31u;
    const auto base=[&](unsigned low,unsigned high) {
        return (std::uint64_t(get(low))<<8u)|(std::uint64_t(get(high)&255u)<<40u);
    };
    if (z) {
        if (!has(10)||!has(12)) return "depth-base-missing";
        result.depth_address=base(10,14);
        if (!result.depth_address||result.depth_address!=base(12,16)) return "depth-read-write-surface";
    }
    if (stencil) {
        if (!has(11)||!has(13)) return "stencil-base-missing";
        result.stencil_address=base(11,15);
        if (!result.stencil_address||result.stencil_address!=base(13,17)) return "stencil-read-write-surface";
    }
    if (z&&(get(8)&(1u<<29u))) {
        if (!has(2)) return "depth-htile-base-missing";
        result.htile_address=base(2,18);
        if (!result.htile_address) return "depth-htile-base-null";
    }
    result.width=(get(3)&0x3fffu)+1u;result.height=((get(3)>>16u)&0x3fffu)+1u;
    if (result.width>8192u||result.height>8192u) return "depth-extent";
    result.active=true;
    output=result;
    return nullptr;
}
#if defined(LSX4_PS5_DESKTOP_PATH)




inline bool PreserveInertAgcDepthAttachment(bool selected,const AgcDepthRegisters& regs,
        std::uint32_t width,std::uint32_t height,AgcDepthAttachment& output,
        bool preserve_noop_stencil = false) {
    if (!selected || output.active || !width || !height) return false;
    AgcDepthAttachment retained;
    if (DecodeAgcDepthAttachment(regs,retained,true) || !retained.active ||
            retained.depth_write ||
            retained.stencil_test || retained.width != width || retained.height != height)
        return false;





    const bool inert_depth = retained.depth_test && retained.depth_compare == 7u;
    const bool inert_stencil = preserve_noop_stencil && !retained.depth_test &&
        (regs.words[19] & 1u) && (regs.words[9] & 1u);
    if (!inert_depth && !inert_stencil) return false;
    output=retained;
    return true;
}
#endif
}
