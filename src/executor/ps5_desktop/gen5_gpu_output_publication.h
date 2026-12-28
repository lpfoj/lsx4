// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_gpu_output_authority.h"
#include "gen5_canonical_image_update.h"
#include <memory>
#include <mutex>
#include <new>

namespace Lsx4::Ps5Desktop {




class Gen5CanonicalPublicationWorkspace {
public:
    static constexpr std::size_t MaxBytes=32u*1024u*1024u;
    static std::shared_ptr<Gen5CanonicalPublicationWorkspace> Create(std::size_t bytes) noexcept {
        if(!bytes || bytes>MaxBytes) return {};
        try {
            auto result=std::shared_ptr<Gen5CanonicalPublicationWorkspace>(new Gen5CanonicalPublicationWorkspace);
            result->storage_=std::make_unique_for_overwrite<std::uint8_t[]>(bytes);
            result->bytes_=bytes;return result;
        } catch(const std::bad_alloc&) {return {};}
    }
    bool CanFit(std::size_t bytes)const noexcept{return storage_&&bytes&&bytes<=bytes_;}
    std::size_t OwnedBytes()const noexcept{return sizeof(*this)+bytes_;}
    template<class Body> bool WithScratch(std::size_t bytes,Body&& body)noexcept {
        if(!CanFit(bytes)) return false;
        const std::lock_guard lock{mutex_};
        return body(std::span<std::uint8_t>{storage_.get(),bytes});
    }
private:
    Gen5CanonicalPublicationWorkspace()=default;
    std::unique_ptr<std::uint8_t[]>storage_;
    std::size_t bytes_{};
    std::mutex mutex_;
};










class Gen5GpuOutputPublication {
public:
    static std::unique_ptr<Gen5GpuOutputPublication> Create(
            std::shared_ptr<const Gen5CanonicalImageUpdate> plan,
            std::shared_ptr<Gen5CanonicalPublicationWorkspace> workspace={}) noexcept {
        if (!plan || !plan->Geometry().guest_bytes ||
                (workspace&&!workspace->CanFit(plan->Geometry().guest_bytes))) return {};
        try {
            auto result = std::unique_ptr<Gen5GpuOutputPublication>(new Gen5GpuOutputPublication);
            if(workspace) result->workspace_=std::move(workspace);
            else result->scratch_ = std::make_unique_for_overwrite<std::uint8_t[]>(plan->Geometry().guest_bytes);
            result->plan_ = std::move(plan);
            return result;
        } catch (const std::bad_alloc&) { return {}; }
    }
    std::size_t OwnedBytes() const noexcept {
        return sizeof(*this) + (scratch_ ? plan_->Geometry().guest_bytes : 0u) + plan_->MetadataBytes();
    }



    void ReleaseMaterializedScratch() noexcept { scratch_.reset();workspace_.reset(); }
    const Gen5CanonicalImageUpdate::Shape& Geometry() const noexcept { return plan_->Geometry(); }



    template<class Read, class Write>
    bool MaterializeRetired(Gen5GpuOutputAuthority& gate, std::span<const std::uint8_t> linear,
                            Read&& read, Write&& write,
                            Gen5CanonicalImageUpdate::Split split=nullptr) noexcept {
        const auto bytes = plan_->Geometry().guest_bytes;
        if(linear.size()!=plan_->Geometry().linear_bytes || gate.PhysicalRange().bytes!=bytes) return false;
        const auto materialize=[&](std::span<std::uint8_t> scratch)noexcept {
            if(!plan_->ValidSpans(linear,scratch))return false;
            return gate.Materialize([&]() noexcept -> Gen5GpuOutputAuthority::Publication {
                const auto read_preserved = [&]() noexcept {
                    if constexpr (requires { read(*plan_,scratch); }) return read(*plan_,scratch);
                    else return read(scratch);
                };
                if (!read_preserved()) return {true, false};
                plan_->ApplyAdmitted(linear, scratch, split);
                return {true, write(std::span<const std::uint8_t>{scratch})};
            });
        };
        if(workspace_)return workspace_->WithScratch(bytes,materialize);
        return scratch_&&materialize({scratch_.get(),bytes});
    }





    template<class Download, class Read, class Write>
    bool Materialize(Gen5GpuOutputAuthority& gate, std::span<std::uint8_t> linear,
                     Download&& download, Read&& read, Write&& write) noexcept {
        const auto bytes = plan_->Geometry().guest_bytes;
        const std::span<std::uint8_t> scratch{scratch_.get(), bytes};
        if (!scratch_ || gate.PhysicalRange().bytes != bytes || !plan_->ValidSpans(linear, scratch)) return false;
        return gate.Materialize([&]() noexcept -> Gen5GpuOutputAuthority::Publication {


            if (!download(linear)) return {};
            if (!read(scratch)) return {true, false};
            plan_->ApplyAdmitted(linear, scratch);
            return {true, write(std::span<const std::uint8_t>{scratch})};
        });
    }
private:
    Gen5GpuOutputPublication() = default;
    std::shared_ptr<const Gen5CanonicalImageUpdate> plan_;
    std::unique_ptr<std::uint8_t[]> scratch_;
    std::shared_ptr<Gen5CanonicalPublicationWorkspace>workspace_;
};
}
#endif
