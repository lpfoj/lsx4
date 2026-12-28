// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_gpu_output_publication.h"
#include <vector>

namespace Lsx4::Ps5Desktop {










template<class Coordinator, class CanonicalReceipt>
class Gen5RetiredOutputJob final : public Coordinator::Job {
public:
    static std::shared_ptr<Gen5RetiredOutputJob> Capture(
            bool successful_retirement,
            std::shared_ptr<const Gen5CanonicalImageUpdate> plan,
            std::shared_ptr<const CanonicalReceipt> canonical,
            std::span<const std::uint8_t> retired_linear) noexcept {
        if (!successful_retirement || !plan || !canonical || !retired_linear.data() ||
                retired_linear.size() != plan->Geometry().linear_bytes ||
                canonical->Range().bytes != plan->Geometry().guest_bytes) return {};
        try {
            auto result = std::shared_ptr<Gen5RetiredOutputJob>(new Gen5RetiredOutputJob);
            result->publication_ = Gen5GpuOutputPublication::Create(std::move(plan));
            if (!result->publication_) return {};
            result->linear_.assign(retired_linear.begin(), retired_linear.end());
            result->canonical_ = std::move(canonical);
            return result;
        } catch (const std::bad_alloc&) { return {}; }
    }
    std::size_t OwnedBytes() const noexcept override {
        return sizeof(*this) + linear_.capacity() + publication_->OwnedBytes();
    }
    const void* ReplacementFamily() const noexcept override { return &replacement_family_; }
    bool FullySupersedes(const typename Coordinator::Job& previous) const noexcept override {
        if (previous.ReplacementFamily() != ReplacementFamily()) return false;
        const auto& old = static_cast<const Gen5RetiredOutputJob&>(previous);


        return canonical_->Range() == old.canonical_->Range() &&
            publication_->Geometry() == old.publication_->Geometry();
    }
    bool Publish(Gen5GpuOutputAuthority& gate) noexcept override {

        if (gate.PhysicalRange() != canonical_->Range()) return false;
        return publication_->Materialize(gate, linear_,
            [](auto) noexcept { return true; },
            [&](auto bytes) noexcept { return canonical_->Read(bytes); },
            [&](auto bytes) noexcept { return canonical_->Write(bytes); });
    }
private:
    static inline const char replacement_family_{};
    Gen5RetiredOutputJob() = default;
    std::vector<std::uint8_t> linear_;
    std::shared_ptr<const CanonicalReceipt> canonical_;
    std::unique_ptr<Gen5GpuOutputPublication> publication_;
};
}
#endif
