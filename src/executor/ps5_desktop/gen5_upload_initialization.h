// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <cstddef>
#include <cstdint>
#include <cstring>
#include <span>

namespace Lsx4::Ps5Desktop {

struct Gen5CompleteUploadRange {
    std::size_t offset{}, bytes{};
};





inline bool InitializeGen5MappedUpload(std::span<std::uint8_t> destination,
        std::size_t payload_bytes, const void* initial_data,
        std::span<const Gen5CompleteUploadRange> complete_uploads, bool optimize) {
    if (payload_bytes > destination.size() ||
        (initial_data != nullptr && !complete_uploads.empty())) return false;
    std::size_t end{};
    for (const auto& range : complete_uploads) {
        if (!range.bytes || range.offset < end || range.offset > payload_bytes ||
            range.bytes > payload_bytes - range.offset) return false;
        end = range.offset + range.bytes;
    }


    if (!optimize || complete_uploads.size() > 256u) {
        if (!destination.empty()) std::memset(destination.data(), 0, destination.size());
    } else if (initial_data != nullptr) {
        if (destination.size() > payload_bytes)
            std::memset(destination.data() + payload_bytes, 0, destination.size() - payload_bytes);
    } else {
        end = 0;
        for (const auto& range : complete_uploads) {
            if (range.offset > end)
                std::memset(destination.data() + end, 0, range.offset - end);
            end = range.offset + range.bytes;
        }
        if (destination.size() > end)
            std::memset(destination.data() + end, 0, destination.size() - end);
    }
    if (initial_data != nullptr && payload_bytes)
        std::memcpy(destination.data(), initial_data, payload_bytes);
    return true;
}

}
