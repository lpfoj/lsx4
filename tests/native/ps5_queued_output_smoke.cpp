// SPDX-License-Identifier: GPL-2.0-or-later

#include "executor/ps5_desktop/gen5_queued_output_job.h"
#include "executor/ps5_desktop/gen5_private_output_mappings.h"
#include "executor/ps5_desktop/gen5_gpu_output_coordinator.h"
#include "executor/ps5_desktop/gen5_queued_vulkan_fence.h"
#include "executor/ps5_desktop/gen5_queued_image_cache.h"
#include "executor/ps5_desktop/gen5_protected_sampled_cache.h"
#include "executor/ps5_desktop/vulkan_presenter.h"
#include <type_traits>
#if defined(LSX4_PS5_DESKTOP_PATH)
using namespace Lsx4::Ps5Desktop;
static_assert(!std::is_copy_constructible_v<Gen5QueuedProducer::Preparation>);
static_assert(std::is_nothrow_move_constructible_v<Gen5QueuedProducer::Preparation>);
static_assert(std::is_default_constructible_v<Gen5PrivateOutputMappings::ProducerReceipt>);
struct NativeFenceApi {
    PFN_vkCreateFence vkCreateFence{};
    PFN_vkDestroyFence vkDestroyFence{};
    PFN_vkQueueSubmit vkQueueSubmit{};
    PFN_vkQueueWaitIdle vkQueueWaitIdle{};
    PFN_vkWaitForFences vkWaitForFences{};
    PFN_vkGetFenceStatus vkGetFenceStatus{};
};

void TypecheckNativeFence(NativeFenceApi api, std::mutex& mutex, VkDevice device,
        VkQueue queue, std::span<const VkCommandBuffer> commands) {
    auto prepared = Gen5QueuedVulkanFence<NativeFenceApi>::Prepare(api, mutex, device, queue, 0);
    if (prepared) prepared.native->Submit(prepared.resolution, commands);
}
struct ImageResource { VkImage image{}; };
struct ImageDeleter {
    VkDevice device{}; PFN_vkDestroyImage destroy{};
    void operator()(ImageResource& resource) const noexcept {
        if (resource.image) destroy(device, resource.image, nullptr);
        resource = {};
    }
};
using RetiredImages = Gen5ProtectedSampledCache<unsigned, ImageResource, ImageDeleter>;
using QueuedImages = Gen5QueuedImageCache<unsigned, ImageResource, ImageDeleter,
    RetiredImages, Gen5QueuedVulkanFence<NativeFenceApi>>;


void TypecheckQueuedImages(NativeFenceApi api, std::mutex& mutex, VkDevice device,
        VkQueue queue, ImageResource resource, ImageDeleter deleter, Gen5ProtectedOutputTicket ticket) {
    auto prepared = Gen5QueuedVulkanFence<NativeFenceApi>::Prepare(api, mutex, device, queue, 0);
    if (!prepared) return;
    RetiredImages retired; QueuedImages queued;
    auto owner = queued.Reserve(retired, 7u, 1u, 4096u, deleter, prepared);
    if (!owner) return;
    auto producer = prepared.resolution.Producer();
    owner->TransferCommitted(resource, ticket);
    prepared.native->Submit(prepared.resolution, {});
    queued.PublishAccepted(owner);
    (void)queued.Find(7u, 1u, [](const auto& value) { return bool(value); });
    (void)producer->AwaitRetirement();
    queued.PromoteRetired(retired); queued.ClearLookup(); retired.ClearLookup();
}
#if defined(__ANDROID__)
static_assert(std::is_same_v<decltype(ResolveVulkanGen5CapturePrivateProducer(nullptr, nullptr)),
    VulkanGen5CapturePrivateProducer>);
static_assert(std::is_same_v<decltype(ResolveVulkanGen5InheritPrivateProducer(nullptr, nullptr)),
    VulkanGen5InheritPrivateProducer>);
static_assert(std::is_same_v<decltype(ResolveVulkanGen5CommitQueuedOutputs(nullptr, nullptr)),
    VulkanGen5CommitQueuedOutputs>);
#endif
#endif
int main() { return 0; }
