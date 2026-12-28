// SPDX-FileCopyrightText: Copyright 2026 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <bit>
#include "shader_recompiler/runtime_info.h"

namespace Shader {

// GCN has eight shared clip/cull export slots. Vulkan counts declared array
// lengths, including holes, against a combined limit. Keep each plane's kind
// but pack its index independently within the corresponding built-in array.
// Derive the interface from enabled exports, not transient Info::stores, so
// generated tessellation stages and restored pipeline caches agree with VS.
struct ClipCullDistanceLayout {
    u8 clip_mask{};
    u8 cull_mask{};

    constexpr u32 ClipCount() const { return std::popcount(clip_mask); }
    constexpr u32 CullCount() const { return std::popcount(cull_mask); }

    static constexpr u32 PackedIndex(u8 mask, u32 guest_index) {
        return std::popcount(u32(mask) & ((1U << guest_index) - 1U));
    }

    constexpr bool Fits(u32 max_clip, u32 max_cull, u32 max_combined) const {
        return ClipCount() <= max_clip && CullCount() <= max_cull &&
               ClipCount() + CullCount() <= max_combined;
    }

    static constexpr ClipCullDistanceLayout FromOutputs(std::span<const OutputMap> outputs) {
        ClipCullDistanceLayout result;
        for (const auto& output : outputs) {
            for (const auto plane : output) {
                if (plane >= Output::ClipDist0 && plane <= Output::ClipDist7) {
                    result.clip_mask |= 1U << (u32(plane) - u32(Output::ClipDist0));
                } else if (plane >= Output::CullDist0 && plane <= Output::CullDist7) {
                    result.cull_mask |= 1U << (u32(plane) - u32(Output::CullDist0));
                }
            }
        }
        return result;
    }

    static ClipCullDistanceLayout FromRuntime(const RuntimeInfo& runtime) {
        if (runtime.stage == Stage::Vertex) {
            return FromOutputs(std::span(runtime.vs_info.outputs).first(runtime.vs_info.num_outputs));
        }
        if (runtime.stage == Stage::Geometry) {
            return FromOutputs(std::span(runtime.gs_info.outputs).first(runtime.gs_info.num_outputs));
        }
        return {};
    }
};

} // namespace Shader
