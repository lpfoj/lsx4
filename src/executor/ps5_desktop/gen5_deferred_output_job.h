// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_gpu_output_publication.h"
#include <limits>

namespace Lsx4::Ps5Desktop {





class Gen5DeferredOutputSource {
public:
    virtual ~Gen5DeferredOutputSource() = default;
    virtual std::size_t LinearBytes() const noexcept = 0;
    virtual std::size_t OwnedBytes() const noexcept = 0;
    virtual bool ReadRetired(std::span<std::uint8_t>) noexcept = 0;
    using Consumer = bool (*)(void*, std::span<const std::uint8_t>) noexcept;



    virtual bool SupportsRetiredBorrow() const noexcept { return false; }
    virtual bool ConsumeRetired(void*, Consumer) noexcept { return false; }
};

template<class Coordinator, class CanonicalReceipt>
class Gen5DeferredOutputJob final : public Coordinator::Job {
public:
    static std::shared_ptr<Gen5DeferredOutputJob> Create(bool producer_retired,
            std::shared_ptr<const Gen5CanonicalImageUpdate> plan,
            std::shared_ptr<const CanonicalReceipt> canonical,
            std::shared_ptr<Gen5DeferredOutputSource> source) noexcept {
        if (!producer_retired || !plan || !canonical || !source ||
                !source->OwnedBytes() || source->LinearBytes() != plan->Geometry().linear_bytes ||
                canonical->Range().bytes != plan->Geometry().guest_bytes) return {};
        try {
            auto job = std::shared_ptr<Gen5DeferredOutputJob>(new Gen5DeferredOutputJob);
            job->publication_ = Gen5GpuOutputPublication::Create(std::move(plan));
            if (!job->publication_) return {};
            const auto bytes = source->LinearBytes();
            const auto scratch_bytes = source->SupportsRetiredBorrow() ? 0u : bytes;
            const auto publication_bytes = job->publication_->OwnedBytes();
            constexpr auto max = std::numeric_limits<std::size_t>::max();
            if (publication_bytes > max - sizeof(*job) ||
                    scratch_bytes > max - sizeof(*job) - publication_bytes ||
                    source->OwnedBytes() > max - sizeof(*job) - publication_bytes - scratch_bytes) return {};

            if (scratch_bytes) job->linear_ = std::make_unique_for_overwrite<std::uint8_t[]>(scratch_bytes);
            job->bytes_ = sizeof(*job) + publication_bytes + scratch_bytes + source->OwnedBytes();
            job->canonical_ = std::move(canonical);
            job->source_ = std::move(source);
            return job;
        } catch (const std::bad_alloc&) { return {}; }
    }
    std::size_t OwnedBytes() const noexcept override { return bytes_; }
    const void* ReplacementFamily() const noexcept override { return &family_; }
    bool FullySupersedes(const typename Coordinator::Job& other) const noexcept override {
        if (other.ReplacementFamily() != ReplacementFamily()) return false;
        const auto& old = static_cast<const Gen5DeferredOutputJob&>(other);
        return canonical_->Range() == old.canonical_->Range() &&
            publication_->Geometry() == old.publication_->Geometry();
    }
    bool Publish(Gen5GpuOutputAuthority& gate) noexcept override {
        if (gate.PhysicalRange() != canonical_->Range()) return false;
        if (!linear_) {
            struct Context { Gen5DeferredOutputJob* job; Gen5GpuOutputAuthority* gate; } context{this, &gate};
            return source_->ConsumeRetired(&context, [](void* opaque, std::span<const std::uint8_t> bytes) noexcept {
                auto& c = *static_cast<Context*>(opaque);
                return c.job->publication_->MaterializeRetired(*c.gate, bytes,
                    [&](auto destination) noexcept { return c.job->canonical_->Read(destination); },
                    [&](auto completed) noexcept { return c.job->canonical_->Write(completed); });
            });
        }
        return publication_->Materialize(gate,
            std::span<std::uint8_t>{linear_.get(), publication_->Geometry().linear_bytes},
            [&](auto destination) noexcept { return source_->ReadRetired(destination); },
            [&](auto bytes) noexcept { return canonical_->Read(bytes); },
            [&](auto bytes) noexcept { return canonical_->Write(bytes); });
    }
private:
    static inline const char family_{};
    Gen5DeferredOutputJob() = default;
    std::size_t bytes_{};
    std::unique_ptr<std::uint8_t[]> linear_;
    std::unique_ptr<Gen5GpuOutputPublication> publication_;
    std::shared_ptr<const CanonicalReceipt> canonical_;
    std::shared_ptr<Gen5DeferredOutputSource> source_;
};
}
#endif
