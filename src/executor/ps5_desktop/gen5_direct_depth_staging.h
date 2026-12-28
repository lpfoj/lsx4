// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
namespace Lsx4::Ps5Desktop {
struct Gen5DirectDepthStagingProof {
    bool selected{}, native_domain{}, cpu_capture{}, gpu_validation{};
    bool direct_depth{}, retained_hit{}, retained_sampled{}, source_pin{};
    bool image{}, memory{}, view{}, depth_only_aspect{};
    bool read{}, written{}, atomic{}, color_copy{}, mutable_feedback{};
    bool buffer_source{}, linear_source{}, zero_source{}, fresh_source{};
};



constexpr bool OmitGen5DirectDepthStaging(const Gen5DirectDepthStagingProof& p) noexcept {
    return p.selected && p.native_domain && !p.cpu_capture && !p.gpu_validation &&
        p.direct_depth && p.retained_hit && p.retained_sampled && p.source_pin &&
        p.image && p.memory && p.view && p.depth_only_aspect && p.read &&
        !p.written && !p.atomic && !p.color_copy && !p.mutable_feedback &&
        !p.buffer_source && !p.linear_source && !p.zero_source && !p.fresh_source;
}
}
#endif
