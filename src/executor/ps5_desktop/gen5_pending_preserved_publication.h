// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "gen5_pending_retile_publication.h"

namespace Lsx4::Ps5Desktop {

struct Gen5PendingPreservedVerification {
    unsigned remaining{16u};
    bool disabled{};
};
struct Gen5PendingPreservedResult {
    bool handled{}, published{}, used_gpu{};
    std::size_t guest_read_bytes{}, scratch_bytes_avoided{};
};






template<class ReadPreserved, class CpuTransform, class Write>
Gen5PendingPreservedResult Gen5PublishPendingPreservedBytes(
        std::size_t size, bool publication_retired,
        const Gen5PendingRetileCandidate& candidate, std::span<std::uint8_t> output,
        const Gen5PendingRetileVerification& retile_verification,
        Gen5PendingPreservedVerification& verification,
        ReadPreserved&& read_preserved, CpuTransform&& cpu_transform, Write&& write) {
    if (!publication_retired || retile_verification.disabled || retile_verification.remaining ||
        verification.disabled || !candidate.retired || !candidate.coverage ||
        !candidate.coverage->ValidFor(size) || !output.data() || output.size() != size ||
        candidate.bytes.size() != size || candidate.bytes.data() != output.data()) return {};
    std::vector<std::uint8_t> oracle;
    const bool verifying = verification.remaining != 0u;
    if (verifying) {
        try { oracle.resize(size); }
        catch (const std::bad_alloc&) { return {}; }
    }
    if (!read_preserved(output, std::span<const Gen5PendingRetileRun>{candidate.coverage->runs},
                        std::span<std::uint8_t>{oracle})) return {};
    Gen5PendingPreservedResult result{true, false, false,
        verifying ? size : size-candidate.coverage->linear_bytes, verifying ? 0u : size};
    if (verifying) {
        if (!cpu_transform(std::span<std::uint8_t>{oracle})) return result;
        --verification.remaining;
        if (std::memcmp(output.data(), oracle.data(), size) != 0) {
            verification.disabled = true;
            result.published = write(std::span<const std::uint8_t>{oracle});
            return result;
        }
    }
    result.published = write(std::span<const std::uint8_t>{output});
    result.used_gpu = result.published;
    return result;
}

}
