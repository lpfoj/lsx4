// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "gen5_gpu_retile_plan.h"

namespace Lsx4::Ps5Desktop {
struct Gen5ColorRetilePlan {
    Gen5GpuDetilePlan swizzle;
    std::size_t table_offset{},descriptor_offset{},descriptor_bytes{},staging_end{};
    std::uint32_t source_word{},table_word{};
};


inline bool MakeGen5ColorRetilePlan(std::uint32_t mode,std::uint32_t width,
        std::uint32_t height,std::uint32_t bytes,std::size_t tiled_bytes,
        std::size_t linear_bytes,std::size_t linear_offset,std::size_t staging_bytes,
        std::size_t alignment,std::size_t max_range,Gen5ColorRetilePlan& out) {
    out={};
    if(!alignment || alignment%4u || linear_offset%4u || staging_bytes%4u ||
            linear_offset>staging_bytes || linear_bytes>staging_bytes-linear_offset ||
            !MakeGen5GpuRetilePlan(mode,width,height,bytes,tiled_bytes,linear_bytes,out.swizzle))return false;
    const auto table_bytes=out.swizzle.tables.size()*sizeof(std::uint32_t);
    if(table_bytes>SIZE_MAX-staging_bytes)return false;
    out.table_offset=staging_bytes;
    out.staging_end=staging_bytes+table_bytes;
    out.descriptor_offset=linear_offset-linear_offset%alignment;
    out.descriptor_bytes=out.staging_end-out.descriptor_offset;
    if(out.descriptor_bytes>max_range || tiled_bytes>max_range ||
            out.descriptor_bytes>UINT32_MAX || out.staging_end>0x20000000u) {
        out={};return false;
    }
    out.source_word=static_cast<std::uint32_t>((linear_offset-out.descriptor_offset)/4u);
    out.table_word=static_cast<std::uint32_t>((out.table_offset-out.descriptor_offset)/4u);
    return true;
}
}
