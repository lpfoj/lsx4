// SPDX-FileCopyrightText: Copyright 2024 shadPS4 Emulator Project
// SPDX-License-Identifier: GPL-2.0-or-later

#pragma once

#include <atomic>
#include <condition_variable>

#include "core/libraries/videoout/buffer.h"
#include "imgui/imgui_texture.h"
#include "video_core/renderer_vulkan/host_passes/arm_asr_pass.h"
#include "video_core/renderer_vulkan/host_passes/fsr_pass.h"
#include "video_core/renderer_vulkan/host_passes/pp_pass.h"
#include "video_core/renderer_vulkan/host_passes/sgsr2_pass.h"
#include "video_core/renderer_vulkan/vk_instance.h"
#include "video_core/renderer_vulkan/vk_scheduler.h"
#include "video_core/renderer_vulkan/vk_swapchain.h"
#include "video_core/texture_cache/texture_cache.h"

namespace Frontend {
class WindowSDL;
}

namespace AmdGpu {
struct Liverpool;
}

namespace Vulkan {

[[nodiscard]] u64 ExecutorGetLivePresentCount() noexcept;
#ifdef __ANDROID__
[[nodiscard]] u64 ExecutorGetGuestFlipCount() noexcept;
void ExecutorNotifyGuestFlip() noexcept;
// Guest flips that actually reached the screen; repeats and blank frames are excluded.
void ExecutorRecordGameFrame() noexcept;
[[nodiscard]] u64 ExecutorGetGameFrameCount() noexcept;
// Longest interval between two game frames since the previous call.
[[nodiscard]] u64 ExecutorExchangeGameFrameMaxIntervalNs() noexcept;
#endif

struct Frame {
    u32 width;
    u32 height;
    VmaAllocation allocation;
    vk::Image image;
    vk::ImageView image_view;
    vk::Fence present_done;
    vk::Semaphore ready_semaphore;
    MasterSemaphore* ready_master{};
    u64 ready_tick;
    // Queued layout of the prepared output, not the guest/source image.
    // Producers own the frame exclusively; consumers hold executor_present_mutex.
    // Failed swapchain acquisition must leave this and ready_* untouched.
    vk::ImageLayout presentation_layout{vk::ImageLayout::eGeneral};
    u64 gpu_timeline_epoch{};
    u64 overlap_trace_frame_token{};
    bool is_hdr{false};
    u8 id{};

    // Protected by Presenter::free_mutex. A frame retained for repeat presentation must never
    // simultaneously be available to GetRenderFrame/RecreateFrame.
    u32 repeat_readers{};
    bool recycle_after_repeat{};
    bool in_free_queue{};

    ImTextureID imgui_texture;
};

enum SchedulerType {
    Draw,
    Present,
    CpuFlip,
};

class Rasterizer;

class Presenter {
public:
    Presenter(Frontend::WindowSDL& window, AmdGpu::Liverpool* liverpool);
    ~Presenter();

    HostPasses::PostProcessingPass::Settings& GetPPSettingsRef() {
        return pp_settings;
    }

    HostPasses::FsrPass::Settings& GetFsrSettingsRef() {
        return fsr_settings;
    }

    Frontend::WindowSDL& GetWindow() const {
        return window;
    }

    Rasterizer& GetRasterizer() const {
        return *rasterizer.get();
    }

    bool IsHDRSupported() const {
        return swapchain.HasHDR();
    }

    void SetHDR(bool enable) {
        if (!IsHDRSupported()) {
            return;
        }
        swapchain.SetHDR(enable);
        pp_settings.hdr = enable ? 1 : 0;
    }

    VideoCore::Image& RegisterVideoOutSurface(
        const Libraries::VideoOut::BufferAttributeGroup& attribute, VAddr cpu_address);

    bool IsVideoOutSurface(const AmdGpu::ColorBuffer& color_buffer) const;

    Frame* PrepareFrame(const Libraries::VideoOut::BufferAttributeGroup& attribute,
                        VAddr cpu_address);

    Frame* PrepareBlankFrame(bool present_thread);

    void Present(Frame* frame, bool is_reusing_frame = false);
    Frame* PrepareLastFrame();

    bool ExecutorPresentReplayRT();

    [[nodiscard]] bool ExecutorLiveDirectPresentActive() const {
        return executor_live_direct_present_active.load(std::memory_order_acquire);
    }

private:
    Frame* GetRenderFrame();
    void ExecutorRecyclePreparedFrame(Frame* frame);
    void QueueFreeFrameLocked(Frame* frame);
    void RecycleFrame(Frame* frame);
    void PublishLastFrame(Frame* frame);
    void ReleaseRepeatFrame(Frame* frame);
    [[nodiscard]] bool HasReclaimableFrameLocked() const;
    bool WaitForFence(vk::Fence fence, const char* where) noexcept;
    bool WaitForFrameReady(Frame* frame, const char* where) noexcept;
    bool AcquireSwapchainImage(const char* where);

    [[nodiscard]] bool IsDeviceLost() const noexcept;
    void MarkDeviceLost(vk::Result result, const char* where) noexcept;
    void MarkTerminal(vk::Result result, const char* where) noexcept;

    void RecreateFrame(Frame* frame, u32 width, u32 height);

    void SetExpectedGameSize(s32 width, s32 height);

private:
    float expected_ratio{1920.0 / 1080.0f};
    u32 expected_frame_width{1920};
    u32 expected_frame_height{1080};

    HostPasses::FsrPass fsr_pass;
    HostPasses::FsrPass::Settings fsr_settings{};
    HostPasses::Sgsr2Pass sgsr2_pass;
    HostPasses::ArmAsrPass arm_asr_pass;
    HostPasses::PostProcessingPass::Settings pp_settings{};
    HostPasses::PostProcessingPass pp_pass;
    Frontend::WindowSDL& window;
    AmdGpu::Liverpool* liverpool;
    Instance instance;
    Scheduler draw_scheduler;
    Scheduler present_scheduler;
    Scheduler flip_scheduler;
    Swapchain swapchain;
    std::unique_ptr<Rasterizer> rasterizer;
    VideoCore::TextureCache& texture_cache;
    vk::UniqueCommandPool command_pool;
    std::vector<Frame> present_frames;
    std::queue<Frame*> free_queue;
    Frame* last_submit_frame{};
    std::mutex free_mutex;
    std::condition_variable free_cv;
    std::condition_variable_any frame_cv;
    std::mutex executor_present_mutex;
    std::atomic_bool device_lost{false};
    std::atomic<bool> executor_live_direct_present_active{false};
    std::atomic<u32> executor_videoout_width{0};
    std::atomic<u32> executor_videoout_height{0};
    u64 mobile_gpu_last_frame_ns{};
    std::optional<ImGui::RefCountedTexture> splash_img;
    std::vector<VAddr> vo_buffers_addr;
};

}
