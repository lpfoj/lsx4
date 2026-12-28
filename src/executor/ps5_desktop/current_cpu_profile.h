// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include "../cpu_tuning.h"

namespace Lsx4::Ps5Desktop {

struct CurrentCpuProfile {
    Executor::CpuTuning::ProfileV1 values{};
    bool loaded{};
    std::string error;
};



inline CurrentCpuProfile ReadCurrentCpuProfile(const std::filesystem::path& root) {
    CurrentCpuProfile result;
    auto candidate = Executor::CpuTuning::PresetProfile(
        Executor::CpuTuning::Preset::Balanced);
    if (root.empty()) {
        result.error = "missing-runtime-root";
    } else if (Executor::CpuTuning::LoadFromFile(
                   root / "runtime-config" / "android-cpu-tuning-v1.ini",
                   candidate, &result.error)) {
        Executor::CpuTuning::ResolveAutomaticRuntimePolicy(candidate);
        result.values = candidate;
        result.loaded = true;
    }
    return result;
}



inline std::uint64_t CurrentCpuCacheIdentity(std::uint64_t executable,
                                           const CurrentCpuProfile& profile) {
    if (executable == 0 || !profile.loaded) return executable;
    auto hash = UINT64_C(1469598103934665603);
    const auto mix = [&](std::uint64_t value) {
        for (unsigned byte = 0; byte < 8; ++byte) {
            hash ^= (value >> (byte * 8)) & 0xffu;
            hash *= UINT64_C(1099511628211);
        }
    };
    mix(UINT64_C(0x5053354350550001));
    mix(executable);
    mix(Executor::CpuTuning::TranslationCacheIdentity(profile.values));
    return hash == 0 ? 1 : hash;
}

}
