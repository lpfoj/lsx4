// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <array>
#include <cstdint>
#include <memory>
#include <span>

namespace Lsx4::Ps5Desktop {




class Gen5GpuOnlyAmmPins {
public:
    struct Range { std::uint64_t address{}, bytes{}, physical{}, owner{}; };
    using Pin = std::shared_ptr<const Range>;
    static bool Overlap(std::uint64_t a, std::uint64_t n,
                        std::uint64_t b, std::uint64_t m) noexcept {
        return n && m && a <= UINT64_MAX-n && b <= UINT64_MAX-m && a < b+m && b < a+n;
    }
#if defined(LSX4_PS5_UNALIASED_CP_HOST_WRITES)








    template<class Mapping>
    const Mapping* UniqueCpuWriteView(std::span<const Mapping> mappings,
            std::uint64_t address, std::uint64_t bytes,
            std::uint64_t physical_size) const noexcept {
        if (!admit_ || !address || !bytes || bytes > 65536u ||
                address > UINT64_MAX-bytes) return nullptr;
        const Mapping* view{};
        for (const auto& candidate : mappings) {
            if (!candidate.address || !candidate.byte_count ||
                    candidate.address > UINT64_MAX-candidate.byte_count ||
                    candidate.direct_offset > physical_size ||
                    candidate.byte_count > physical_size-candidate.direct_offset)
                return nullptr;
            if (!Overlap(address,bytes,candidate.address,candidate.byte_count)) continue;
            if (view || address < candidate.address || bytes > candidate.byte_count ||
                    address-candidate.address > candidate.byte_count-bytes ||
                    candidate.guest_protection != 3u || (candidate.gpu_protection & ~0x30u))
                return nullptr;
            view=&candidate;
        }
        if (!view) return nullptr;
        const auto physical=view->direct_offset+(address-view->address);
        for (const auto& candidate : mappings)
            if (&candidate != view && Overlap(physical,bytes,candidate.direct_offset,candidate.byte_count))
                return nullptr;
        if (ConflictsPhysical(physical,bytes)) return nullptr;
        return view;
    }
#endif
    template<class Mapping>
    Pin Acquire(std::span<const Mapping> mappings, std::uint64_t address,
                std::uint64_t bytes, std::uint64_t owner, std::uint64_t physical_size) noexcept {
        if (!admit_ || !address || !bytes || !owner || address > UINT64_MAX-bytes) return {};
        const Mapping* view{};
        for (const auto& candidate : mappings) {
            if (!candidate.byte_count || candidate.address > UINT64_MAX-candidate.byte_count ||
                    candidate.direct_offset > physical_size ||
                    candidate.byte_count > physical_size-candidate.direct_offset) return {};
            if (!Overlap(address,bytes,candidate.address,candidate.byte_count)) continue;
            if (view || address < candidate.address || bytes > candidate.byte_count ||
                    address-candidate.address > candidate.byte_count-bytes ||
                    candidate.guest_protection || candidate.gpu_protection != 0x30u) return {};
            view=&candidate;
        }
        if (!view) return {};
        const auto physical=view->direct_offset+(address-view->address);
        for (const auto& candidate : mappings)
            if (&candidate != view && Overlap(physical,bytes,candidate.direct_offset,candidate.byte_count))
                return {};
        for (auto& slot : pins_) {
            auto pin=slot.lock();
            if (pin && pin->address==address && pin->bytes==bytes &&
                    pin->physical==physical && pin->owner==owner) return pin;
        }
        for (auto& slot : pins_) if (slot.expired()) {
            try {
                auto pin=std::make_shared<const Range>(Range{address,bytes,physical,owner});
                slot=pin; return pin;
            } catch (...) { return {}; }
        }
        return {};
    }
    bool ConflictsVirtual(std::uint64_t address,std::uint64_t bytes) const noexcept {
        for (const auto& slot:pins_) if (auto pin=slot.lock())
            if (Overlap(address,bytes,pin->address,pin->bytes)) return true;
        return false;
    }
    bool ConflictsPhysical(std::uint64_t address,std::uint64_t bytes) const noexcept {
        for (const auto& slot:pins_) if (auto pin=slot.lock())
            if (Overlap(address,bytes,pin->physical,pin->bytes)) return true;
        return false;
    }



    void DisableAdmission() noexcept { admit_=false; }
private:
    bool admit_{true};
    std::array<std::weak_ptr<const Range>,64> pins_;
};
}
#endif
