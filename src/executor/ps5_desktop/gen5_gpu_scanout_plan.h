// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "agc_video_scanout.h"
#include <array>
#include <limits>

namespace Lsx4::Ps5Desktop {


struct Gen5GpuScanoutPlan {
    std::array<std::uint32_t,5> push{};
    std::array<std::uint32_t,2> groups{};
    std::size_t source_bytes{},input_bytes{},output_bytes{};
    std::array<std::uint32_t,256> axes{};
    bool valid{};
};
inline Gen5GpuScanoutPlan MakeGen5GpuScanoutPlan(std::uint32_t width,
    std::uint32_t height,std::uint64_t format) {
    Gen5GpuScanoutPlan p;
    p.source_bytes=AgcVideoOut32StorageBytes(width,height);
    if(!p.source_bytes||!AgcVideoOut32Format(format))return p;
    p.output_bytes=std::size_t(width)*height*4u;
    p.input_bytes=p.source_bytes+sizeof(p.axes);

    if(p.input_bytes>128u*1024u*1024u||p.output_bytes>128u*1024u*1024u)return p;
    const auto& eq=*AgcNativeSwizzleEquation(27u,4u);
    for(unsigned i=0;i<128u;++i){
        p.axes[i]=AgcNativeSwizzleTerm(eq,i,0);
        p.axes[128u+i]=AgcNativeSwizzleTerm(eq,i,12);
    }
    const auto flags=((format>>56u)==0x81u?2u:0u)|((format&0x22000000ull)?1u:0u);
    p.push={width,height,(width+127u)/128u,static_cast<std::uint32_t>(p.source_bytes/4u),flags};
    p.groups={(width+127u)/128u,height};
    p.valid=true;return p;
}
inline bool Gen5GpuScanoutLimits(const Gen5GpuScanoutPlan& p,
    std::uint64_t storage_range,std::uint32_t storage_count,std::uint32_t push_bytes,
    std::uint32_t invocations,std::uint32_t group_x,
    const std::uint32_t* counts) {
    return p.valid&&p.input_bytes<=storage_range&&p.output_bytes<=storage_range&&
        storage_count>=2u&&push_bytes>=20u&&invocations>=128u&&group_x>=128u&&
        counts[0]>=p.groups[0]&&counts[1]>=p.groups[1]&&counts[2]>=1u;
}
}
