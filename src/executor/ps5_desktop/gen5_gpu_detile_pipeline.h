// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "vulkan_driver_dispatch.h"
#include <array>
#include <span>
namespace Lsx4::Ps5Desktop {


struct Gen5GpuDetilePipeline {
    VkDescriptorSetLayout set_layout{};
    VkPipelineLayout layout{};
    VkPipeline pipeline{};
    void Destroy(VulkanDriverDispatch& d,VkDevice device){
        if(pipeline)d.vkDestroyPipeline(device,pipeline,nullptr);
        if(layout)d.vkDestroyPipelineLayout(device,layout,nullptr);
        if(set_layout)d.vkDestroyDescriptorSetLayout(device,set_layout,nullptr);
        *this={};
    }
    bool Ensure(VulkanDriverDispatch& d,VkDevice device,bool rows=false){
        if(pipeline)return true;
        const std::array<VkDescriptorSetLayoutBinding,2> bindings{{
            {0,VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,1,VK_SHADER_STAGE_COMPUTE_BIT,nullptr},
            {1,VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,1,VK_SHADER_STAGE_COMPUTE_BIT,nullptr}}};
        const VkDescriptorSetLayoutCreateInfo si{VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO,
            nullptr,0,2,bindings.data()};
        if(d.vkCreateDescriptorSetLayout(device,&si,nullptr,&set_layout)!=VK_SUCCESS)return false;
        const VkPushConstantRange push{VK_SHADER_STAGE_COMPUTE_BIT,0,28};
        const VkPipelineLayoutCreateInfo li{VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO,
            nullptr,0,1,&set_layout,1,&push};
        if(d.vkCreatePipelineLayout(device,&li,nullptr,&layout)!=VK_SUCCESS){Destroy(d,device);return false;}
        static constexpr std::uint32_t code[]={
#include "gen5_gpu_detile_spirv.inc"
        };
        static constexpr std::uint32_t row_code[]={
#include "gen5_gpu_detile_rows_spirv.inc"
        };
        VkShaderModule module{};
        const VkShaderModuleCreateInfo mi{VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,nullptr,0,
            rows?sizeof(row_code):sizeof(code),rows?row_code:code};
        if(d.vkCreateShaderModule(device,&mi,nullptr,&module)!=VK_SUCCESS){Destroy(d,device);return false;}
        const VkPipelineShaderStageCreateInfo stage{VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO,
            nullptr,0,VK_SHADER_STAGE_COMPUTE_BIT,module,"main",nullptr};
        const VkComputePipelineCreateInfo ci{VK_STRUCTURE_TYPE_COMPUTE_PIPELINE_CREATE_INFO,
            nullptr,0,stage,layout,VK_NULL_HANDLE,-1};
        const auto result=d.vkCreateComputePipelines(device,VK_NULL_HANDLE,1,&ci,nullptr,&pipeline);
        d.vkDestroyShaderModule(device,module,nullptr);
        if(result!=VK_SUCCESS){Destroy(d,device);return false;}
        return true;
    }
};
}
