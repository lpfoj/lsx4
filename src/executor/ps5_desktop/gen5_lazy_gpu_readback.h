// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_deferred_output_job.h"
#include "gen5_frame_resource_budget.h"
#include <vulkan/vulkan.h>
#include <cstring>
#include <mutex>
#include <array>
#include <atomic>

namespace Lsx4::Ps5Desktop {





template<class Api, class ImagePin>
class Gen5LazyGpuReadback final : public Gen5DeferredOutputSource {
public:
    static inline std::atomic<std::uint64_t> borrowed_reads{}, borrowed_bytes{};




    class Pool {
    public:
        static constexpr std::size_t MaxBytes = 64u * 1024u * 1024u;
        struct Statistics { std::uint64_t requests{}, hits{}, admissions{}, refusals{}; std::size_t owned{}; };
        explicit Pool(std::size_t limit = MaxBytes) : limit_(std::min(limit, MaxBytes)) {}


        static constexpr std::size_t ExtendedMaxBytes = 320u * 1024u * 1024u;
        struct Extended {};
        Pool(Extended, std::size_t limit) : limit_(std::min(limit, ExtendedMaxBytes)) {}
        explicit Pool(const Gen5FrameResourceBudget& policy) : limit_(policy.ReadbackBytes()) {}
        ~Pool() { Close(); }
        void Close() noexcept {
            const std::lock_guard lock{mutex_};
            closed_ = true;
            for (auto& entry : idle_) Drop(entry);
        }
        Statistics Stats() const noexcept { const std::lock_guard lock{mutex_}; return stats_; }
        std::size_t BudgetLimit()const noexcept{return limit_;}
    private:
        friend class Gen5LazyGpuReadback;
        void Drop(Gen5LazyGpuReadback*& entry) noexcept {
            if (!entry) return;
            stats_.owned -= entry->pool_charge_;
            entry->pool_charge_ = 0;
            delete entry; entry = nullptr;
        }
        Gen5LazyGpuReadback* Take(VkDevice device, VkQueue queue, unsigned family,
                std::mutex& queue_mutex, std::size_t bytes, std::size_t budget, bool batch, bool demand) noexcept {
            const std::lock_guard lock{mutex_};
            ++stats_.requests;
            if (closed_) return nullptr;
            for (auto& entry : idle_) if (entry && entry->device_ == device &&
                    entry->queue_ == queue && entry->family_ == family &&
                    &entry->queue_mutex_ == &queue_mutex && entry->bytes_ == bytes &&
                    entry->batch_ == batch && entry->demand_ == demand && entry->OwnedBytes() <= budget) {
                auto* result = entry; entry = nullptr; ++stats_.hits; return result;
            }
            return nullptr;
        }
        bool Admit(std::size_t bytes) noexcept {
            const std::lock_guard lock{mutex_};
            if (closed_ || bytes > limit_) { ++stats_.refusals; return false; }
            for (auto& entry : idle_) {
                if (bytes <= limit_ - stats_.owned) break;
                Drop(entry);
            }
            if (bytes > limit_ - stats_.owned) { ++stats_.refusals; return false; }
            stats_.owned += bytes; ++stats_.admissions; return true;
        }
        void Return(Gen5LazyGpuReadback* entry) noexcept {
            const std::lock_guard lock{mutex_};
            if (!closed_ && entry->prepared_ && !entry->failed_ && entry->device_ && entry->pool_charge_) {



                entry->image_pin_.reset();
                for (auto& slot : idle_) if (!slot) { slot = entry; return; }
            }
            Drop(entry);
        }
        mutable std::mutex mutex_;
        std::array<Gen5LazyGpuReadback*, 32> idle_{};
        Statistics stats_;
        std::size_t limit_;
        bool closed_{};
    };
    static std::shared_ptr<Gen5LazyGpuReadback> Create(const Api& api,
            std::mutex& queue_mutex, VkDevice device, VkQueue queue, unsigned family,
            const VkPhysicalDeviceMemoryProperties& properties, ImagePin image_pin,
            VkImage image, unsigned width, unsigned height, std::size_t bytes,
            bool producer_retired_general) noexcept {
        if (!producer_retired_general || !device || !queue || !image_pin || !image ||
                !width || !height || !bytes || bytes > 32u * 1024u * 1024u) return {};
        auto result = PrepareForRetiredProducer(api, queue_mutex, device, queue, family,
            properties, std::move(image_pin), image, width, height, bytes);
        if (result) result->producer_ready_ = true;
        return result;
    }


    static std::shared_ptr<Gen5LazyGpuReadback> PrepareForRetiredProducer(const Api& api,
            std::mutex& queue_mutex, VkDevice device, VkQueue queue, unsigned family,
            const VkPhysicalDeviceMemoryProperties& properties, ImagePin image_pin,
            VkImage image, unsigned width, unsigned height, std::size_t bytes,
            std::size_t owned_budget = 64u*1024u*1024u,
            std::shared_ptr<Pool> recycling = {}, VkImageAspectFlags aspect = VK_IMAGE_ASPECT_COLOR_BIT,
            bool batch = false, VkImageAspectFlags barrier_aspect = 0, bool demand = false) noexcept {
        if (batch && demand) return {};
        if (!barrier_aspect) barrier_aspect = aspect;
        const auto depth_stencil = VK_IMAGE_ASPECT_DEPTH_BIT | VK_IMAGE_ASPECT_STENCIL_BIT;
        if ((barrier_aspect != aspect && barrier_aspect != depth_stencil) ||
                (aspect & barrier_aspect) != aspect ||
                (aspect == VK_IMAGE_ASPECT_COLOR_BIT && barrier_aspect != aspect)) return {};
        if (!device || !queue || !image_pin || !image || !width || !height ||
                !bytes || bytes > 32u*1024u*1024u || owned_budget < sizeof(Gen5LazyGpuReadback) ||
                bytes > owned_budget - sizeof(Gen5LazyGpuReadback) ||
                (aspect != VK_IMAGE_ASPECT_COLOR_BIT && aspect != VK_IMAGE_ASPECT_DEPTH_BIT &&
                 aspect != VK_IMAGE_ASPECT_STENCIL_BIT)) return {};
        try {
            auto* reused = recycling ? recycling->Take(device, queue, family, queue_mutex, bytes, owned_budget, batch, demand) : nullptr;
            auto result = std::shared_ptr<Gen5LazyGpuReadback>(reused ? reused : new Gen5LazyGpuReadback(
                api, queue_mutex, device, queue, {}, bytes), [recycling](auto* source) noexcept {
                    if (recycling) recycling->Return(source); else delete source;
                });
            result->image_pin_ = std::move(image_pin);
            result->prepared_ = result->producer_ready_ = result->ready_ = result->failed_ = false;
            result->batch_ = batch;
            result->demand_ = demand;
            result->batch_recorded_ = false;
            result->batch_image_ = image;
            result->batch_width_ = width;
            result->batch_height_ = height;
            result->batch_aspect_ = aspect;
            result->batch_barrier_aspect_ = barrier_aspect;
            if (reused) {
                if (!batch && !demand && (result->api_.vkResetCommandBuffer(result->command_, 0) != VK_SUCCESS ||
                        result->api_.vkResetFences(device, 1, &result->fence_) != VK_SUCCESS ||
                        !result->Record(image, width, height, aspect))) return {};
                result->prepared_ = true;
                return result;
            }


            if (!result->Prepare(family, properties, image, width, height, owned_budget, recycling.get(), aspect)) return {};
            result->frozen_ = std::make_unique_for_overwrite<std::uint8_t[]>(bytes);
            result->prepared_ = true;
            return result;
        } catch (const std::bad_alloc&) { return {}; }
    }
    bool ActivateAfterRetirement(bool successful_general_retirement) noexcept {
        const std::lock_guard lock{mutex_};
        if (!successful_general_retirement || failed_ || !device_ ||
                !prepared_ || (batch_ ? !batch_recorded_ : (!demand_ && !command_))) return false;
        producer_ready_ = true;
        if (batch_) ready_ = true;
        return true;
    }



    bool RecordInProducer(VkCommandBuffer command) noexcept {
        const std::lock_guard lock{mutex_};
        if (!batch_ || !prepared_ || batch_recorded_ || producer_ready_ || failed_ ||
                !command || !device_ || !buffer_ || !map_) return false;
        RecordCopy(command, batch_image_, batch_width_, batch_height_, batch_aspect_, batch_barrier_aspect_);
        batch_recorded_ = true;
        return true;
    }
    ~Gen5LazyGpuReadback() override {



        ReleaseGpu();
    }
    std::size_t LinearBytes() const noexcept override { return bytes_; }
    std::size_t OwnedBytes() const noexcept override { return sizeof(*this) + bytes_ + allocation_; }
    bool SupportsRetiredBorrow() const noexcept override { return true; }
    bool ConsumeRetired(void* context, Gen5DeferredOutputSource::Consumer consume) noexcept override {
        const std::lock_guard lock{mutex_};
        if (!consume || !Download()) return false;



        const bool completed = consume(context, RetiredBytes());
        if (completed) {
            borrowed_reads.fetch_add(1, std::memory_order_relaxed);
            borrowed_bytes.fetch_add(bytes_, std::memory_order_relaxed);
        }
        return completed;
    }
    bool ReadRetired(std::span<std::uint8_t> out) noexcept override {
        const std::lock_guard lock{mutex_};
        if (out.size() != bytes_ || !out.data() || !Download()) return false;
        std::memcpy(out.data(), RetiredBytes().data(), bytes_);
        return true;
    }
    bool FreezeForDeviceClose() noexcept {
        const std::lock_guard lock{mutex_};
        const bool ok = Download();


        if (ok && map_) std::memcpy(frozen_.get(), map_, bytes_);
        ReleaseGpu();
        return ok;
    }
private:
    std::span<const std::uint8_t> RetiredBytes() const noexcept {
        return {map_ ? static_cast<const std::uint8_t*>(map_) : frozen_.get(), bytes_};
    }
    Gen5LazyGpuReadback(const Api& api, std::mutex& mutex, VkDevice device,
            VkQueue queue, ImagePin pin, std::size_t bytes)
        : api_(api), queue_mutex_(mutex), device_(device), queue_(queue),
          image_pin_(std::move(pin)), bytes_(bytes) {}
    bool Prepare(unsigned family, const VkPhysicalDeviceMemoryProperties& props,
                 VkImage image, unsigned width, unsigned height, std::size_t owned_budget, Pool* recycling,
                 VkImageAspectFlags aspect) noexcept {
        family_ = family;
        const VkBufferCreateInfo bi{VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO, nullptr, 0,
            bytes_, VK_BUFFER_USAGE_TRANSFER_DST_BIT, VK_SHARING_MODE_EXCLUSIVE, 0, nullptr};
        if (api_.vkCreateBuffer(device_, &bi, nullptr, &buffer_) != VK_SUCCESS) return false;
        VkMemoryRequirements req{};api_.vkGetBufferMemoryRequirements(device_, buffer_, &req);
        if (!req.size || req.size > 64u*1024u*1024u ||
                req.size > owned_budget - sizeof(*this) - bytes_) return false;
        const auto required = VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT | VK_MEMORY_PROPERTY_HOST_COHERENT_BIT |
            VK_MEMORY_PROPERTY_HOST_CACHED_BIT;
        unsigned type = props.memoryTypeCount;
        for (unsigned i=0; i<props.memoryTypeCount && i<32; ++i)
            if ((req.memoryTypeBits & (1u<<i)) && (props.memoryTypes[i].propertyFlags & required)==required) {
                type=i;break;
            }
        if (type>=props.memoryTypeCount) return false;
        if (recycling) {
            const auto charge = sizeof(*this) + bytes_ + req.size;
            if (!recycling->Admit(charge)) return false;
            pool_charge_ = charge;
        }
        const VkMemoryAllocateInfo ai{VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,nullptr,req.size,type};
        if (api_.vkAllocateMemory(device_, &ai, nullptr, &memory_) != VK_SUCCESS) return false;
        allocation_=req.size;
        if (api_.vkBindBufferMemory(device_, buffer_, memory_, 0) != VK_SUCCESS ||
                api_.vkMapMemory(device_, memory_, 0, bytes_, 0, &map_) != VK_SUCCESS || !map_) return false;
        if (batch_ || demand_) return true;
        return PrepareCommands(family, recycling != nullptr, image, width, height, aspect);
    }
    bool PrepareCommands(unsigned family, bool recycling, VkImage image,
                         unsigned width, unsigned height, VkImageAspectFlags aspect) noexcept {
        if (command_) {
            return api_.vkResetCommandBuffer(command_, 0) == VK_SUCCESS &&
                api_.vkResetFences(device_, 1, &fence_) == VK_SUCCESS && Record(image, width, height, aspect);
        }
        const VkCommandPoolCreateInfo pi{VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO,nullptr,
            VK_COMMAND_POOL_CREATE_TRANSIENT_BIT | ((recycling || demand_) ? VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT : 0u),family};
        if (api_.vkCreateCommandPool(device_, &pi, nullptr, &pool_) != VK_SUCCESS) return false;
        const VkCommandBufferAllocateInfo ci{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,nullptr,
            pool_,VK_COMMAND_BUFFER_LEVEL_PRIMARY,1};
        if (api_.vkAllocateCommandBuffers(device_,&ci,&command_) != VK_SUCCESS) return false;
        const VkFenceCreateInfo fi{VK_STRUCTURE_TYPE_FENCE_CREATE_INFO,nullptr,0};
        if (api_.vkCreateFence(device_,&fi,nullptr,&fence_) != VK_SUCCESS) return false;
        return Record(image, width, height, aspect);
    }
    bool Record(VkImage image, unsigned width, unsigned height, VkImageAspectFlags aspect) noexcept {
        const VkCommandBufferBeginInfo begin{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,nullptr,
            VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT,nullptr};
        if (api_.vkBeginCommandBuffer(command_,&begin) != VK_SUCCESS) return false;
        RecordCopy(command_, image, width, height, aspect, batch_barrier_aspect_);
        return api_.vkEndCommandBuffer(command_)==VK_SUCCESS;
    }
    void RecordCopy(VkCommandBuffer command, VkImage image, unsigned width, unsigned height,
                    VkImageAspectFlags aspect, VkImageAspectFlags barrier_aspect) noexcept {
        const VkImageMemoryBarrier image_barrier{VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER,nullptr,
            VK_ACCESS_MEMORY_WRITE_BIT,VK_ACCESS_TRANSFER_READ_BIT,VK_IMAGE_LAYOUT_GENERAL,VK_IMAGE_LAYOUT_GENERAL,
            VK_QUEUE_FAMILY_IGNORED,VK_QUEUE_FAMILY_IGNORED,image,{barrier_aspect,0,1,0,1}};
        api_.vkCmdPipelineBarrier(command,VK_PIPELINE_STAGE_ALL_COMMANDS_BIT,VK_PIPELINE_STAGE_TRANSFER_BIT,
            0,0,nullptr,0,nullptr,1,&image_barrier);
        const VkBufferImageCopy copy{0,0,0,{aspect,0,0,1},{0,0,0},{width,height,1}};
        api_.vkCmdCopyImageToBuffer(command,image,VK_IMAGE_LAYOUT_GENERAL,buffer_,1,&copy);
        const VkMemoryBarrier host{VK_STRUCTURE_TYPE_MEMORY_BARRIER,nullptr,VK_ACCESS_TRANSFER_WRITE_BIT,VK_ACCESS_HOST_READ_BIT};
        api_.vkCmdPipelineBarrier(command,VK_PIPELINE_STAGE_TRANSFER_BIT,VK_PIPELINE_STAGE_HOST_BIT,
            0,1,&host,0,nullptr,0,nullptr);
    }
    bool Download() noexcept {
        if (ready_) return true;
        if (failed_ || !producer_ready_ || !device_ || !map_) return false;
        if (demand_ && !PrepareCommands(family_, true, batch_image_, batch_width_, batch_height_, batch_aspect_)) {
            failed_ = true;
            return false;
        }
        if (!command_) return false;
        const VkSubmitInfo submit{VK_STRUCTURE_TYPE_SUBMIT_INFO,nullptr,0,nullptr,nullptr,1,&command_,0,nullptr};
        VkResult status;
        { const std::lock_guard queue_lock{queue_mutex_};status=api_.vkQueueSubmit(queue_,1,&submit,fence_); }
        if (status != VK_SUCCESS) { failed_=true;return false; }
        do { status=api_.vkWaitForFences(device_,1,&fence_,VK_TRUE,UINT64_C(10000000000)); }
        while (status==VK_TIMEOUT);
        if (status!=VK_SUCCESS && status!=VK_ERROR_DEVICE_LOST) {


            VkResult drained;
            do { const std::lock_guard queue_lock{queue_mutex_};drained=api_.vkQueueWaitIdle(queue_); }
            while (drained!=VK_SUCCESS && drained!=VK_ERROR_DEVICE_LOST);
        }
        if (status!=VK_SUCCESS) { failed_=true;return false; }
        ready_=true;
        return true;
    }
    void ReleaseGpu() noexcept {
        if (!device_) return;
        if (fence_) api_.vkDestroyFence(device_,fence_,nullptr);
        if (pool_) api_.vkDestroyCommandPool(device_,pool_,nullptr);
        if (map_) api_.vkUnmapMemory(device_,memory_);
        if (buffer_) api_.vkDestroyBuffer(device_,buffer_,nullptr);
        if (memory_) api_.vkFreeMemory(device_,memory_,nullptr);
        image_pin_.reset();
        device_={};queue_={};fence_={};pool_={};command_={};map_={};buffer_={};memory_={};
    }
    Api api_;
    std::mutex& queue_mutex_;
    std::mutex mutex_;
    VkDevice device_{};VkQueue queue_{};ImagePin image_pin_;
    std::size_t bytes_{},allocation_{},pool_charge_{};
    unsigned family_{};
    std::unique_ptr<std::uint8_t[]> frozen_;
    VkBuffer buffer_{};VkDeviceMemory memory_{};void* map_{};
    VkCommandPool pool_{};VkCommandBuffer command_{};VkFence fence_{};
    bool ready_{},failed_{},producer_ready_{},prepared_{};
    bool batch_{}, batch_recorded_{}, demand_{};
    VkImage batch_image_{};
    unsigned batch_width_{}, batch_height_{};
    VkImageAspectFlags batch_aspect_{};
    VkImageAspectFlags batch_barrier_aspect_{};
};
}
#endif
