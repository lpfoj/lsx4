// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include "common/types.h"
#include "video_core/renderer_vulkan/vk_common.h"

namespace Vulkan {

// One-shot platform probe for zero-copy guest memory (KGSL user-address import,
// dma_heap allocation + Vulkan dma-buf import, coherency and bandwidth).
// Active only when files/lsx4-home/run-diag-zero-copy-spike exists; logs
// [EXECUTOR_ZERO_COPY_SPIKE] lines. No-op off Android.
void ExecutorZeroCopySpike(vk::PhysicalDevice physical_device, vk::Device device, vk::Queue queue,
                           u32 queue_family, bool has_fd_ext, bool has_dmabuf_ext);

} // namespace Vulkan
