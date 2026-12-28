// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "gen5_gpu_detile_plan.h"

namespace Lsx4::Ps5Desktop {


inline bool MakeGen5GpuRetilePlan(std::uint32_t mode, std::uint32_t width,
        std::uint32_t height, std::uint32_t bytes, std::size_t tiled_bytes,
        std::size_t linear_bytes, Gen5GpuDetilePlan& out, std::uint32_t depth=1) {
    out={};
    if (bytes < 4u || !MakeGen5GpuDetilePlan(mode,width,height,bytes,
            tiled_bytes,linear_bytes,out,depth) || out.linear_bytes != linear_bytes) {
        out={}; return false;
    }


    out.table_word=static_cast<std::uint32_t>(linear_bytes/4u);
    return true;
}
}
