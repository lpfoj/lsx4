// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "gen5_snapshot_scratch.h"
#include <vector>

namespace Lsx4::Ps5Desktop {





template<class Read, class Transform, class Write>
bool Gen5PublishFreshRetiledBytes(Gen5SnapshotScratch& scratch, std::size_t size,
                                  bool reuse, Read&& read, Transform&& transform,
                                  Write&& write) {
    const auto publish = [&](std::uint8_t* bytes, std::size_t count) {
        const std::span<std::uint8_t> span{bytes, count};
        return read(span) && transform(span) && write(std::span<const std::uint8_t>{span});
    };
    if (!reuse || size == 0u) {
        std::vector<std::uint8_t> bytes(size);
        return publish(bytes.data(), bytes.size());
    }
    auto lease = scratch.Acquire(size);
    return lease.GenerateAll([&](void* bytes, std::size_t count) {
        return publish(static_cast<std::uint8_t*>(bytes), count);
    });
}

}
