// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <vulkan/vulkan.h>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <optional>

namespace Lsx4::Ps5Desktop {



class Gen5NativeDepthClear {
public:
    static std::optional<Gen5NativeDepthClear> Create(bool selected, bool command,
            bool deferred, bool observed, bool whole_overwrite, bool exact_receipt,
            VkFormat format, unsigned plane, unsigned elements, std::uint32_t value,
            std::uint32_t width, std::uint32_t height, std::size_t linear_bytes) noexcept {
        if (!selected || !command || !deferred || observed || !whole_overwrite || !exact_receipt ||
                plane>1 || !width || !height || width>8192 || height>8192 ||
                linear_bytes!=std::uint64_t(width)*height*elements) return {};
        Gen5NativeDepthClear result;
        result.format_=format;result.width_=width;result.height_=height;
        if (!plane) {


            if (elements!=4 || (format!=VK_FORMAT_D32_SFLOAT && format!=VK_FORMAT_D32_SFLOAT_S8_UINT) ||
                    (value!=0u && value!=0x3f800000u)) return {};
            result.aspect_=VK_IMAGE_ASPECT_DEPTH_BIT;
            result.value_.depth=std::bit_cast<float>(value);
        } else {
            if (elements!=1 || value>255 || (format!=VK_FORMAT_S8_UINT &&
                    format!=VK_FORMAT_D32_SFLOAT_S8_UINT)) return {};
            result.aspect_=VK_IMAGE_ASPECT_STENCIL_BIT;result.value_.stencil=value;
        }
        return result;
    }
    bool Record(PFN_vkCmdClearDepthStencilImage command, VkCommandBuffer commands,
            VkImage image, bool creation_admitted, const VkImageCreateInfo& creation,
            VkFormatFeatureFlags features) const noexcept {
        if (!command || !commands || !image || !creation_admitted ||
                !(features&VK_FORMAT_FEATURE_TRANSFER_DST_BIT) ||
                creation.sType!=VK_STRUCTURE_TYPE_IMAGE_CREATE_INFO || creation.pNext || creation.flags ||
                creation.imageType!=VK_IMAGE_TYPE_2D || creation.format!=format_ ||
                creation.extent.width!=width_ || creation.extent.height!=height_ || creation.extent.depth!=1 ||
                creation.mipLevels!=1 || creation.arrayLayers!=1 || creation.samples!=VK_SAMPLE_COUNT_1_BIT ||
                creation.tiling!=VK_IMAGE_TILING_OPTIMAL ||
                (creation.usage&(VK_IMAGE_USAGE_TRANSFER_DST_BIT|VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT))!=
                    (VK_IMAGE_USAGE_TRANSFER_DST_BIT|VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT) ||
                creation.sharingMode!=VK_SHARING_MODE_EXCLUSIVE || creation.queueFamilyIndexCount ||
                creation.pQueueFamilyIndices || creation.initialLayout!=VK_IMAGE_LAYOUT_UNDEFINED) return false;



        const VkImageSubresourceRange range{aspect_,0,1,0,1};
        command(commands,image,VK_IMAGE_LAYOUT_TRANSFER_DST_OPTIMAL,&value_,1,&range);
        return true;
    }
private:
    VkFormat format_{};
    std::uint32_t width_{},height_{};
    VkImageAspectFlags aspect_{};
    VkClearDepthStencilValue value_{};
};





class Gen5NativeDepthClearDispatch {
public:
    template<class Resolve>
    PFN_vkCmdClearDepthStencilImage Get(VkDevice device, std::uint64_t generation,
            Resolve&& resolve) noexcept {
        if (!device || !generation) return nullptr;
        if (device_!=device || generation_!=generation) {
            device_=device;generation_=generation;
            command_=reinterpret_cast<PFN_vkCmdClearDepthStencilImage>(resolve(device,"vkCmdClearDepthStencilImage"));
        }
        return command_;
    }
private:
    VkDevice device_{};std::uint64_t generation_{};
    PFN_vkCmdClearDepthStencilImage command_{};
};
}
#endif
