// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "gen5_compute_recompiler.h"

namespace Lsx4::Ps5Desktop {
#if defined(LSX4_PS5_DESKTOP_PATH)



inline std::uint64_t Gen5SparseShaderLookupHash(
    const std::vector<std::uint64_t>& key,
    std::span<const std::uint32_t> code) {
    std::uint64_t hash = UINT64_C(1469598103934665603);
    const auto mix = [&](std::uint64_t value) {
        hash ^= value;
        hash *= UINT64_C(1099511628211);
    };
    for (const auto word : key) mix(word);
    mix(code.size());
    if (code.size() <= 16u) {
        for (const auto word : code) mix(word);
    } else {

        for (std::size_t i = 0; i < 16u; ++i)
            mix(code[((code.size() - 1u) * i) / 15u]);
    }
    return hash;
}
#endif


inline std::vector<std::uint64_t> Gen5ShaderReuseKey(const Gen5ComputeCompileRequest& r) {
    std::vector<std::uint64_t> key;
#if defined(LSX4_PS5_RESERVED_SHADER_KEY)


    if(r.immutable_spirv_output && r.vertex_fetch.attributes.size()<=32u)
        key.reserve(128u+8u*r.vertex_fetch.attributes.size());
#endif
    const auto add = [&](const auto& words) {
        for (const auto word : words) key.push_back(static_cast<std::uint64_t>(word));
    };
#if defined(LSX4_PS5_DESKTOP_PATH)
    key.push_back(std::uint32_t(r.optimize_spirv));
#endif
    key.push_back(r.shader_address);
    add(r.local_size); add(r.compute_group_id); add(r.dispatch_threads);
    add(std::array{
        r.compute_thread_ids_num, r.compute_workgroup_register, r.compute_lds_dwords,
        std::uint32_t(r.compute_tg_size_en), std::uint32_t(r.dispatch_thread_dimensions),
        r.shader_trap_enabled.has_value() ? (r.shader_trap_enabled.value() ? 2u : 1u) : 0u});
    add(r.pixel_interpolator_settings);
    add(r.pixel_target_output_mode); add(r.pixel_target_export_mapping);
    add(std::array{
        r.pixel_input_count, r.pixel_input_enable, r.pixel_input_address,
        r.pixel_mrt_output_mask, std::uint32_t(r.pixel_kill_enable),
        std::uint32_t(r.pixel_depth_export_enable), std::uint32_t(r.pixel_sample_mask_export_enable),
        std::uint32_t(r.pixel_early_z), std::uint32_t(r.pixel_execute_on_noop),
        std::uint32_t(r.pixel_dual_source_blending), r.pixel_alpha_blend_source,
        r.wave_size, r.user_data_base, r.user_data_count, r.descriptor_set, std::uint32_t(r.stage),
        std::uint32_t(r.vertex_fetch.embedded), r.vertex_fetch.attrib_reg, r.vertex_fetch.buffer_reg});
    key.push_back(r.vertex_fetch.attributes.size());
    for (const auto& attribute : r.vertex_fetch.attributes) {
        auto descriptor = attribute.descriptor;
        if (r.stage == Gen5ShaderStage::Vertex && r.vertex_fetch.embedded) {





            descriptor[0] = 0u;
            descriptor[1] &= 0xffff0000u;
#if defined(LSX4_PS5_DESKTOP_PATH)



            if (r.certified_vertex_program_identity) descriptor[2] = 0u;
#endif
        }
        add(descriptor);
        add(std::array{attribute.semantic, attribute.register_start, attribute.components, attribute.fetch_index});
    }
    return key;
}
}
