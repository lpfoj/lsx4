// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

namespace Vulkan {

template <typename Runtime>
bool ExactWarmUpRuntimeMatches(const Runtime& cached, const Runtime& live) {
    // RuntimeInfo::operator== compares the active stage payload, not these
    // translation inputs. Do not let the cache admission inherit that shortcut.
    if (cached.stage != live.stage ||
        cached.num_user_data != live.num_user_data ||
        cached.num_input_vgprs != live.num_input_vgprs ||
        cached.num_allocated_vgprs != live.num_allocated_vgprs ||
        cached.fp_denorm_mode32 != live.fp_denorm_mode32 ||
        cached.fp_round_mode32 != live.fp_round_mode32) {
        return false;
    }
    if (cached.stage == decltype(cached.stage)::Compute &&
        cached.cs_info.shared_memory_size != live.cs_info.shared_memory_size) {
        return false;
    }
    return cached == live;
}

// Archive permutation indices are discovery-order-local, not semantic shader
// identities. The live specialization matcher intentionally permits unbound
// resources; cache admission must instead compare the complete saved contract.
// Vector equality also checks lengths before comparing resource elements.
template <typename Specialization>
bool ExactWarmUpSpecializationMatches(const Specialization& cached,
                                     const Specialization& live) {
    return cached.start == live.start &&
           ExactWarmUpRuntimeMatches(cached.runtime_info, live.runtime_info) &&
           cached.bitset == live.bitset &&
           cached.fetch_shader_data == live.fetch_shader_data &&
           cached.vs_attribs == live.vs_attribs &&
           cached.buffers == live.buffers &&
           cached.images == live.images &&
           cached.fmasks == live.fmasks &&
           cached.samplers == live.samplers;
}

} // namespace Vulkan
