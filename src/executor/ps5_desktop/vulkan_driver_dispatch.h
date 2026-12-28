// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <vulkan/vulkan.h>



#define LSX4_PS5_VK_GLOBAL_COMMANDS(X) \
    X(vkCreateInstance) \
    X(vkEnumerateInstanceExtensionProperties) \
    X(vkEnumerateInstanceLayerProperties)

#define LSX4_PS5_VK_INSTANCE_COMMANDS(X) \
    X(vkDestroyInstance) \
    X(vkCreateAndroidSurfaceKHR) \
    X(vkDestroySurfaceKHR) \
    X(vkEnumeratePhysicalDevices) \
    X(vkEnumerateDeviceExtensionProperties) \
    X(vkGetPhysicalDeviceFeatures) \
    X(vkGetPhysicalDeviceFormatProperties) \
    X(vkGetPhysicalDeviceImageFormatProperties) \
    X(vkGetPhysicalDeviceMemoryProperties) \
    X(vkGetPhysicalDeviceProperties) \
    X(vkGetPhysicalDeviceQueueFamilyProperties) \
    X(vkGetPhysicalDeviceSurfaceCapabilitiesKHR) \
    X(vkGetPhysicalDeviceSurfaceFormatsKHR) \
    X(vkGetPhysicalDeviceSurfacePresentModesKHR) \
    X(vkGetPhysicalDeviceSurfaceSupportKHR) \
    X(vkCreateDevice) \
    X(vkGetDeviceProcAddr)

#define LSX4_PS5_VK_DEVICE_COMMANDS(X) \
    X(vkDestroyDevice) \
    X(vkAcquireNextImageKHR) \
    X(vkAllocateCommandBuffers) \
    X(vkAllocateDescriptorSets) \
    X(vkAllocateMemory) \
    X(vkBeginCommandBuffer) \
    X(vkBindBufferMemory) \
    X(vkBindImageMemory) \
    X(vkCmdBeginRenderPass) \
    X(vkCmdBindDescriptorSets) \
    X(vkCmdBindIndexBuffer) \
    X(vkCmdBindPipeline) \
    X(vkCmdBindVertexBuffers) \
    X(vkCmdBlitImage) \
    X(vkCmdClearColorImage) \
    X(vkCmdCopyBuffer) \
    X(vkCmdCopyBufferToImage) \
    X(vkCmdCopyImage) \
    X(vkCmdCopyImageToBuffer) \
    X(vkCmdDispatch) \
    X(vkCmdDraw) \
    X(vkCmdDrawIndexed) \
    X(vkCmdEndRenderPass) \
    X(vkCmdPipelineBarrier) \
    X(vkCmdPushConstants) \
    X(vkCmdResetQueryPool) \
    X(vkCmdSetBlendConstants) \
    X(vkCmdSetDepthBias) \
    X(vkCmdSetLineWidth) \
    X(vkCmdSetScissor) \
    X(vkCmdSetStencilCompareMask) \
    X(vkCmdSetStencilReference) \
    X(vkCmdSetStencilWriteMask) \
    X(vkCmdSetViewport) \
    X(vkCmdWriteTimestamp) \
    X(vkCreateBuffer) \
    X(vkCreateCommandPool) \
    X(vkCreateComputePipelines) \
    X(vkCreateDescriptorPool) \
    X(vkCreateDescriptorSetLayout) \
    X(vkCreateFence) \
    X(vkCreateFramebuffer) \
    X(vkCreateGraphicsPipelines) \
    X(vkCreateImage) \
    X(vkCreateImageView) \
    X(vkCreatePipelineCache) \
    X(vkCreatePipelineLayout) \
    X(vkCreateQueryPool) \
    X(vkCreateRenderPass) \
    X(vkCreateSampler) \
    X(vkCreateSemaphore) \
    X(vkCreateShaderModule) \
    X(vkCreateSwapchainKHR) \
    X(vkDestroyBuffer) \
    X(vkDestroyCommandPool) \
    X(vkDestroyDescriptorPool) \
    X(vkDestroyDescriptorSetLayout) \
    X(vkDestroyFence) \
    X(vkDestroyFramebuffer) \
    X(vkDestroyImage) \
    X(vkDestroyImageView) \
    X(vkDestroyPipeline) \
    X(vkDestroyPipelineCache) \
    X(vkDestroyPipelineLayout) \
    X(vkDestroyQueryPool) \
    X(vkDestroyRenderPass) \
    X(vkDestroySampler) \
    X(vkDestroySemaphore) \
    X(vkDestroyShaderModule) \
    X(vkDestroySwapchainKHR) \
    X(vkDeviceWaitIdle) \
    X(vkEndCommandBuffer) \
    X(vkFreeCommandBuffers) \
    X(vkFreeDescriptorSets) \
    X(vkFreeMemory) \
    X(vkGetBufferMemoryRequirements) \
    X(vkGetDeviceQueue) \
    X(vkGetFenceStatus) \
    X(vkGetImageMemoryRequirements) \
    X(vkGetPipelineCacheData) \
    X(vkGetQueryPoolResults) \
    X(vkGetSwapchainImagesKHR) \
    X(vkMapMemory) \
    X(vkQueuePresentKHR) \
    X(vkQueueSubmit) \
    X(vkQueueWaitIdle) \
    X(vkResetCommandBuffer) \
    X(vkResetDescriptorPool) \
    X(vkResetFences) \
    X(vkUnmapMemory) \
    X(vkUpdateDescriptorSets) \
    X(vkWaitForFences)

namespace Lsx4::Ps5Desktop {



struct VulkanDriverDispatch {
    PFN_vkGetInstanceProcAddr vkGetInstanceProcAddr{};
#define LSX4_PS5_DECLARE_VK(name) PFN_##name name{};
    LSX4_PS5_VK_GLOBAL_COMMANDS(LSX4_PS5_DECLARE_VK)
    LSX4_PS5_VK_INSTANCE_COMMANDS(LSX4_PS5_DECLARE_VK)
    LSX4_PS5_VK_DEVICE_COMMANDS(LSX4_PS5_DECLARE_VK)
#undef LSX4_PS5_DECLARE_VK

    const char* LoadGlobal(PFN_vkGetInstanceProcAddr selected) {
        if (!selected) return "vkGetInstanceProcAddr";
        VulkanDriverDispatch candidate{};
        candidate.vkGetInstanceProcAddr = selected;
#define LSX4_PS5_LOAD_GLOBAL(name) \
        candidate.name = reinterpret_cast<PFN_##name>(selected(VK_NULL_HANDLE, #name)); \
        if (!candidate.name) return #name;
        LSX4_PS5_VK_GLOBAL_COMMANDS(LSX4_PS5_LOAD_GLOBAL)
#undef LSX4_PS5_LOAD_GLOBAL
        *this = candidate;
        return nullptr;
    }

    const char* LoadInstance(VkInstance instance) {
        if (!instance || !vkGetInstanceProcAddr) return "instance-dispatch-not-ready";
        auto candidate = *this;
#define LSX4_PS5_LOAD_INSTANCE(name) \
        candidate.name = reinterpret_cast<PFN_##name>(vkGetInstanceProcAddr(instance, #name)); \
        if (!candidate.name) return #name;
        LSX4_PS5_VK_INSTANCE_COMMANDS(LSX4_PS5_LOAD_INSTANCE)
#undef LSX4_PS5_LOAD_INSTANCE
        *this = candidate;
        return nullptr;
    }

    const char* LoadDevice(VkDevice device) {
        if (!device || !vkGetDeviceProcAddr) return "device-dispatch-not-ready";
        auto candidate = *this;
#define LSX4_PS5_LOAD_DEVICE(name) \
        candidate.name = reinterpret_cast<PFN_##name>(vkGetDeviceProcAddr(device, #name)); \
        if (!candidate.name) return #name;
        LSX4_PS5_VK_DEVICE_COMMANDS(LSX4_PS5_LOAD_DEVICE)
#undef LSX4_PS5_LOAD_DEVICE
        *this = candidate;
        return nullptr;
    }
};

}
