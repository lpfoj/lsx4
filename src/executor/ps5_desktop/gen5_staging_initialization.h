// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "gen5_upload_initialization.h"
#include <algorithm>
#include <vector>

namespace Lsx4::Ps5Desktop {







class Gen5StagingInitialization {
    struct Pending { Gen5CompleteUploadRange range; bool ready{}; };
    std::vector<Pending> ranges_;
    bool initialized_{};

    bool Complete(std::size_t offset, std::size_t bytes) {
        if (!initialized_) return false;
        for (auto& pending : ranges_) {
            if (pending.range.offset != offset || pending.range.bytes != bytes) continue;
            if (pending.ready) return false;
            pending.ready = true;
            return true;
        }
        return false;
    }
public:
    bool Initialize(std::span<std::uint8_t> destination, std::size_t payload,
            std::span<const Gen5CompleteUploadRange> image_ranges, bool optimize) {
        if (initialized_ || payload > destination.size()) return false;
        std::size_t end{};
        for (const auto& range : image_ranges) {
            if (!range.bytes || range.offset < end || range.offset > payload ||
                    range.bytes > payload - range.offset) return false;
            end = range.offset + range.bytes;
        }

        ranges_.reserve(image_ranges.size());
        for (const auto& range : image_ranges) ranges_.push_back({range, false});
        if (!optimize || image_ranges.size() > 256u) {
            if (!destination.empty()) std::memset(destination.data(), 0, destination.size());
        } else {
            end = 0;
            for (const auto& range : image_ranges) {
                if (range.offset > end)
                    std::memset(destination.data() + end, 0, range.offset - end);
                end = range.offset + range.bytes;
            }
            if (destination.size() > end)
                std::memset(destination.data() + end, 0, destination.size() - end);
        }
        initialized_ = true;
        return true;
    }

    bool CompleteCpu(std::size_t offset, std::size_t bytes) { return Complete(offset, bytes); }


    bool RecordDetile(std::size_t offset, std::size_t bytes, std::uint32_t words) {
        return bytes && bytes % 4u == 0u && std::uint64_t(words) * 4u == bytes &&
            Complete(offset, bytes);
    }
    bool ReadyForTransfer() const {
        return initialized_ && std::all_of(ranges_.begin(), ranges_.end(),
            [](const auto& pending) { return pending.ready; });
    }
};
}
