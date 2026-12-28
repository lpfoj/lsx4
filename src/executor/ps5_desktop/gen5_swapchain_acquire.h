// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <vulkan/vulkan.h>
namespace Lsx4::Ps5Desktop {




inline constexpr VkPipelineStageFlags Gen5SwapchainAcquireSourceStage() noexcept {
    return VK_PIPELINE_STAGE_ALL_COMMANDS_BIT;
}
}
#endif
