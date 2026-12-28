// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <vulkan/vulkan.h>
#include <array>
#include <bit>
#include <cstdint>
#include <memory>
#include <new>
#include <optional>

namespace Lsx4::Ps5Desktop {




template<std::size_t MaxEntries = 256>
class Gen5DeviceSamplerCache {
    static_assert(MaxEntries > 0);
    using Key = std::array<std::uint32_t,16>;
    struct Entry { Key key{}; VkSampler sampler{}; };
    struct Owner {
        VkDevice device{};
        std::uint64_t generation{};
        PFN_vkDestroySampler destroy{};
        std::array<Entry,MaxEntries> entries{};
        std::size_t count{};
        ~Owner() noexcept {
            for (std::size_t i=0;i<count;++i) destroy(device,entries[i].sampler,nullptr);
        }
    };
    std::unique_ptr<Owner> owner_;
    bool closed_{};
    static Key MakeKey(const VkSamplerCreateInfo& i) noexcept {


        return {i.flags,std::uint32_t(i.magFilter),std::uint32_t(i.minFilter),
            std::uint32_t(i.mipmapMode),std::uint32_t(i.addressModeU),
            std::uint32_t(i.addressModeV),std::uint32_t(i.addressModeW),
            std::bit_cast<std::uint32_t>(i.mipLodBias),i.anisotropyEnable,
            std::bit_cast<std::uint32_t>(i.maxAnisotropy),i.compareEnable,
            std::uint32_t(i.compareOp),std::bit_cast<std::uint32_t>(i.minLod),
            std::bit_cast<std::uint32_t>(i.maxLod),std::uint32_t(i.borderColor),
            i.unnormalizedCoordinates};
    }
public:
    struct Statistics {std::uint64_t requests{},hits{},creates{},bypasses{},failures{};} stats;


    std::optional<VkResult> Borrow(VkDevice device,std::uint64_t generation,
            const VkSamplerCreateInfo& info,PFN_vkCreateSampler create,
            PFN_vkDestroySampler destroy,VkSampler& out) noexcept {
        ++stats.requests;
        if (closed_ || !device || !generation || !create || !destroy || out ||
                info.sType!=VK_STRUCTURE_TYPE_SAMPLER_CREATE_INFO || info.pNext) {
            ++stats.bypasses; return std::nullopt;
        }
        if (!owner_) {
            owner_.reset(new(std::nothrow) Owner{});
            if (!owner_) {++stats.bypasses;return std::nullopt;}
            owner_->device=device;owner_->generation=generation;owner_->destroy=destroy;
        }
        if (owner_->device!=device || owner_->generation!=generation || owner_->destroy!=destroy) {
            ++stats.bypasses;return std::nullopt;
        }
        const auto key=MakeKey(info);
        for (std::size_t i=0;i<owner_->count;++i) if(owner_->entries[i].key==key) {
            out=owner_->entries[i].sampler;++stats.hits;return VK_SUCCESS;
        }
        if (owner_->count==MaxEntries) {++stats.bypasses;return std::nullopt;}
        VkSampler sampler{};
        const auto result=create(device,&info,nullptr,&sampler);
        if (result!=VK_SUCCESS || !sampler) {
            ++stats.failures;
            return result==VK_SUCCESS ? VK_ERROR_INITIALIZATION_FAILED : result;
        }
        owner_->entries[owner_->count++]={key,sampler};
        out=sampler;++stats.creates;return VK_SUCCESS;
    }
    void CloseAfterDeviceRetirement() noexcept {closed_=true;owner_.reset();}
};
}
#endif
