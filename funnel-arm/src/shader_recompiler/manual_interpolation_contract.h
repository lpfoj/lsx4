// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <cstring>
#include <type_traits>
#include "shader_recompiler/info.h"

namespace Shader {
// Compare every semantic resource member; C++ padding is not shader state.
// Hardware descriptor words and the captured user data remain byte-exact.
// No guest reads, descriptor remapping or resource-order changes in this check.
inline u32 InterpolationResourceMismatchMask(const Info& a, const Info& b) {
    const auto same = [](const auto& x, const auto& y) {
        using T = typename std::decay_t<decltype(x)>::value_type;
        static_assert(std::is_trivially_copyable_v<T>);
        return x.size() == y.size() &&
               (x.empty() || std::memcmp(x.data(), y.data(), x.size() * sizeof(T)) == 0);
    };
    const auto members = [](const auto& x, const auto& y, const auto& equal) {
        return x.size() == y.size() && std::equal(x.begin(), x.end(), y.begin(), equal);
    };
    const bool metadata = a.stage == b.stage && a.l_stage == b.l_stage && a.pgm_hash == b.pgm_hash &&
           a.pgm_base == b.pgm_base && a.ud_mask.mask == b.ud_mask.mask &&
           a.uses_dma == b.uses_dma && a.mrt_mask == b.mrt_mask &&
           a.has_fetch_shader == b.has_fetch_shader &&
           a.fetch_shader_sgpr_base == b.fetch_shader_sgpr_base &&
           a.tess_consts_dword_offset == b.tess_consts_dword_offset &&
           a.tess_consts_ptr_base == b.tess_consts_ptr_base;
    const bool buffers = members(a.buffers, b.buffers, [](const auto& x, const auto& y) {
        return x.sharp_idx == y.sharp_idx && x.used_types == y.used_types &&
            std::memcmp(&x.inline_cbuf, &y.inline_cbuf, sizeof(x.inline_cbuf)) == 0 &&
            x.buffer_type == y.buffer_type && x.instance_attrib == y.instance_attrib &&
            x.is_written == y.is_written && x.is_formatted == y.is_formatted;
    });
    const bool images = members(a.images, b.images, [](const auto& x, const auto& y) {
        return x.sharp_idx == y.sharp_idx && x.is_depth == y.is_depth &&
            x.is_atomic == y.is_atomic && x.is_array == y.is_array &&
            x.is_written == y.is_written && x.is_r128 == y.is_r128 &&
            x.mip_fallback_mode == y.mip_fallback_mode &&
            x.constant_mip_index == y.constant_mip_index;
    });
    const bool samplers = members(a.samplers, b.samplers, [](const auto& x, const auto& y) {
        return x.sharp_idx == y.sharp_idx &&
            std::memcmp(&x.inline_sampler, &y.inline_sampler, sizeof(x.inline_sampler)) == 0 &&
            x.is_inline_sampler == y.is_inline_sampler &&
            x.associated_image == y.associated_image && x.disable_aniso == y.disable_aniso;
    });
    const bool fmasks = members(a.fmasks, b.fmasks, [](const auto& x, const auto& y) {
        return x.sharp_idx == y.sharp_idx;
    });
    const bool nodes = members(a.srt_info.portable_nodes, b.srt_info.portable_nodes,
        [](const auto& x, const auto& y) { return x.parent == y.parent && x.ptr_off_dw == y.ptr_off_dw; });
    const bool copies = members(a.srt_info.portable_copies, b.srt_info.portable_copies,
        [](const auto& x, const auto& y) { return x.node == y.node &&
            x.src_off_dw == y.src_off_dw && x.dst_off_dw == y.dst_off_dw; });
    const bool walker = (!a.srt_info.walker_func || !a.srt_info.portable_nodes.empty()) &&
                        (!b.srt_info.walker_func || !b.srt_info.portable_nodes.empty());
    return (!metadata << 0) | (!buffers << 1) | (!images << 2) | (!samplers << 3) |
           (!fmasks << 4) | (!same(a.FlattenedUserData(), b.FlattenedUserData()) << 5) |
           ((a.srt_info.flattened_bufsize_dw != b.srt_info.flattened_bufsize_dw) << 6) |
           (!nodes << 7) | (!copies << 8) | (!walker << 9);
}
inline bool SameInterpolationResources(const Info& a, const Info& b) {
    return InterpolationResourceMismatchMask(a, b) == 0;
}
}
