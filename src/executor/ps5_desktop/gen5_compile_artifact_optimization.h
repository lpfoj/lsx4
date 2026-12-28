// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include "gen5_compute_recompiler.h"
#include "gen5_spirv_optimizer.h"

namespace Lsx4::Ps5Desktop {




inline bool OptimizeGen5CompileArtifact(const Gen5ComputeCompileRequest& request,
                                       std::vector<std::uint32_t>& spirv) {


    if (!request.optimize_spirv || request.stage != Gen5ShaderStage::Compute) return false;
    std::vector<std::uint32_t> candidate;
    std::string error;
    const bool ok = request.stage == Gen5ShaderStage::Compute
        ? OptimizeGen5ComputeSpirvCandidate(spirv, candidate, error)
        : OptimizeGen5SpirvCandidate(spirv, candidate, error);
    if (!ok) return false;
    spirv.swap(candidate);
    return true;
}

inline std::span<const std::uint32_t> SelectGen5FinalGraphicsArtifact(
        bool enabled, std::span<const std::uint32_t> original,
        std::vector<std::uint32_t>& owned, bool& applied) {
    owned.clear(); applied = false;
    if (!enabled) return original;
    std::string error;
    if (!OptimizeGen5SpirvCandidate(original, owned, error)) {
        owned.clear(); return original;
    }
    applied = true;
    return owned;
}

}
