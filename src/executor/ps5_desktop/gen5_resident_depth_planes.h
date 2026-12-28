// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <algorithm>
#include <array>
#include <cstdint>

namespace Lsx4::Ps5Desktop {






template<class ImageCache, std::size_t Capacity = 64>
class Gen5ResidentDepthPlanes {
    template<class P> static bool QueueReadable(const P& pin) {
        if constexpr (requires { pin->GpuQueueReadable(); }) return pin->GpuQueueReadable();
        else return pin->GpuReadable();
    }
public:
    using Pin = typename ImageCache::Pin;
    template<class Key>
    static const auto* Ticket(const Pin& pin, const Key& key, unsigned plane) noexcept {
        using T = typename decltype(pin->Tickets())::value_type;
        if (!pin || key.size() < 18 || plane > 2) return static_cast<const T*>(nullptr);
        const unsigned base = plane == 0 ? 5 : plane == 1 ? 10 : 15;
        const auto address = key[base], bytes = key[base + (plane == 2 ? 1 : 3)];
        if (!address || !bytes) return static_cast<const T*>(nullptr);
        const auto tickets = pin->Tickets();
        const auto found = std::find_if(tickets.begin(), tickets.end(), [&](const auto& t) {
            return t.address == address && t.bytes == bytes;
        });
        return found == tickets.end() ? nullptr : &*found;
    }
    void Publish(const Pin& pin, std::uint64_t generation) noexcept {
        if (!pin || !generation || !QueueReadable(pin)) return;
        const auto& key = pin->KeyValue();
        if (key.size() < 18 || key[0] != UINT64_C(0x4450544851554555)) return;
        for (auto& entry : entries_) if (entry.pin && entry.pin->KeyValue() == key) {
            entry = {pin, generation}; return;
        }
        entries_[cursor_++ % Capacity] = {pin, generation};
    }



    template<class Key, class Validate>
    Pin FindPlane(const Key& wanted, unsigned plane, std::uint64_t generation, Validate&& validate) const {
        if (plane > 1 || wanted.size() < 18) return {};
        for (const auto& entry : entries_) {
            const auto& pin = entry.pin;
            if (!pin || entry.generation != generation || !QueueReadable(pin)) continue;
            const auto& key = pin->KeyValue();
            if (!std::equal(key.begin(), key.begin() + 5, wanted.begin())) continue;
            const unsigned base = plane == 0 ? 5 : 10;
            if (!std::equal(key.begin() + base, key.begin() + base + 5, wanted.begin() + base)) continue;
            if (const auto* ticket = Ticket(pin, key, plane); ticket && validate(*ticket)) return pin;
        }
        return {};
    }



    template<class Key, class Validate>
    Pin FindExpandedMetadata(const Key& wanted, std::uint64_t generation, Validate&& validate) const {
        if (wanted.size() < 18) return {};
        for (const auto& entry : entries_) {
            const auto& pin = entry.pin;
            if (!pin || entry.generation != generation || !QueueReadable(pin)) continue;
            const auto& key = pin->KeyValue();
            if (!std::equal(key.begin(), key.begin() + 5, wanted.begin()) ||
                    !std::equal(key.begin() + 15, key.begin() + 18, wanted.begin() + 15)) continue;
            if (const auto* ticket = Ticket(pin, key, 2); ticket && validate(*ticket)) return pin;
        }
        return {};
    }



    template<class Match, class Validate>
    Pin FindSampledPlane(std::uint64_t generation, Match&& match, Validate&& validate) const {
        for (const auto& entry : entries_) {
            const auto& pin = entry.pin;
            if (!pin || entry.generation != generation || !QueueReadable(pin)) continue;
            const auto plane = match(pin->KeyValue(),pin->ResourceValue());
            if (plane > 1) continue;
            if (const auto* ticket = Ticket(pin,pin->KeyValue(),plane); ticket && validate(*ticket)) return pin;
        }
        return {};
    }
    template<class Validate>
    void Prune(Validate&& validate) {
        for (auto& entry : entries_) if (entry.pin) {
            bool live = QueueReadable(entry.pin);
            if (live) {
                live = false;
                for (unsigned plane = 0; plane < 3; ++plane)
                    if (const auto* ticket = Ticket(entry.pin, entry.pin->KeyValue(), plane))
                        live |= validate(*ticket);
            }
            if (!live) entry = {};
        }
    }
    void Clear() noexcept { for (auto& entry : entries_) entry = {}; }


    template<class Validate>
    void PruneSome(Validate&& validate, std::size_t count = 1) {
        for (std::size_t i = 0; i < std::min(count, Capacity); ++i) {
            auto& entry = entries_[prune_cursor_++ % Capacity];
            if (!entry.pin) continue;
            bool live = QueueReadable(entry.pin);
            if (live) {
                live = false;
                for (unsigned plane = 0; plane < 3; ++plane)
                    if (const auto* ticket = Ticket(entry.pin, entry.pin->KeyValue(), plane))
                        live |= validate(*ticket);
            }
            if (!live) entry = {};
        }
    }
private:
    struct Entry { Pin pin; std::uint64_t generation{}; };
    std::array<Entry, Capacity> entries_{};
    std::size_t cursor_{};
    std::size_t prune_cursor_{};
};
}
#endif
