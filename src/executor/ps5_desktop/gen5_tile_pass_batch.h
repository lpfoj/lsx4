// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include "gen5_deferred_draw_admission.h"
#include "gen5_inline_raster_packet.h"
#include <vulkan/vulkan.h>
#include <array>
#include <cstdint>
#include <span>
#include <memory>
#include <type_traits>

namespace Lsx4::Ps5Desktop {



using Gen5TilePassKey = std::array<std::uint64_t, 128>;
template<class T> std::uint64_t Gen5TileHandle(T value) {
    if constexpr (std::is_pointer_v<T>) return reinterpret_cast<std::uintptr_t>(value);
    else return value;
}
inline bool MakeGen5TilePassKey(const VkRenderPassCreateInfo& pass,
        std::span<const VkImageView> views, std::uint32_t width, std::uint32_t height,
        std::uint64_t generation, Gen5TilePassKey& output,
        bool immutable_depth = false, bool depth_only = false,
        bool feedback_depth = false, VkImageAspectFlags sampled_readonly_aspects = 0) noexcept {
    if (!generation || !width || !height || pass.sType != VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO ||
            pass.pNext || pass.flags || pass.subpassCount != 1 || !pass.pSubpasses ||
            pass.dependencyCount || pass.pDependencies || !pass.attachmentCount ||
            pass.attachmentCount > 9 || !pass.pAttachments || views.size() != pass.attachmentCount)
        return false;
    const auto& sub = *pass.pSubpasses;
    if (sub.flags || sub.pipelineBindPoint != VK_PIPELINE_BIND_POINT_GRAPHICS ||
            sub.inputAttachmentCount || sub.pInputAttachments || sub.pResolveAttachments ||
            sub.preserveAttachmentCount || sub.pPreserveAttachments ||
            sub.colorAttachmentCount > 8 ||
            (sub.colorAttachmentCount && !sub.pColorAttachments) ||
            (!sub.colorAttachmentCount && (!depth_only || !sub.pDepthStencilAttachment)))
        return false;
    Gen5TilePassKey key{};
    std::size_t at{};
    key[at++]=generation; key[at++]=width; key[at++]=height;
    key[at++]=pass.attachmentCount; key[at++]=sub.colorAttachmentCount;
    for (unsigned i=0;i<pass.attachmentCount;++i) {
        const auto& a=pass.pAttachments[i];
        const bool depth = sub.pDepthStencilAttachment && sub.pDepthStencilAttachment->attachment == i;



        const bool borrowed = immutable_depth && depth && a.initialLayout == VK_IMAGE_LAYOUT_GENERAL;
        const bool feedback = feedback_depth && depth && !immutable_depth &&
            a.initialLayout == VK_IMAGE_LAYOUT_ATTACHMENT_FEEDBACK_LOOP_OPTIMAL_EXT;
        const auto layout = borrowed ? VK_IMAGE_LAYOUT_GENERAL : feedback ?
            VK_IMAGE_LAYOUT_ATTACHMENT_FEEDBACK_LOOP_OPTIMAL_EXT : depth ?
            VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL : VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL;
        const auto store = borrowed ? VK_ATTACHMENT_STORE_OP_NONE : VK_ATTACHMENT_STORE_OP_STORE;
        if (!views[i] || a.flags || a.format == VK_FORMAT_UNDEFINED || a.samples != VK_SAMPLE_COUNT_1_BIT ||
                a.loadOp != VK_ATTACHMENT_LOAD_OP_LOAD || a.storeOp != store ||
                a.initialLayout != layout || a.finalLayout != layout) return false;
        if (a.stencilLoadOp != (depth ? VK_ATTACHMENT_LOAD_OP_LOAD : VK_ATTACHMENT_LOAD_OP_DONT_CARE) ||
                a.stencilStoreOp != (depth ? store : VK_ATTACHMENT_STORE_OP_DONT_CARE))
            return false;
        for (unsigned j=0;j<i;++j) if (views[j]==views[i]) return false;
        for (std::uint64_t value : {Gen5TileHandle(views[i]), std::uint64_t(a.format),
                std::uint64_t(a.samples), std::uint64_t(a.loadOp), std::uint64_t(a.storeOp),
                std::uint64_t(a.stencilLoadOp), std::uint64_t(a.stencilStoreOp),
                std::uint64_t(a.initialLayout), std::uint64_t(a.finalLayout)}) key[at++]=value;
    }
    std::array<bool,9> used{};
    for (unsigned i=0;i<sub.colorAttachmentCount;++i) {
        const auto& r=sub.pColorAttachments[i];
        if (r.attachment != VK_ATTACHMENT_UNUSED && (r.attachment >= pass.attachmentCount ||
                r.layout != VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL || used[r.attachment] ||
                pass.pAttachments[r.attachment].initialLayout != r.layout)) return false;
        if (r.attachment != VK_ATTACHMENT_UNUSED) used[r.attachment]=true;
        key[at++]=r.attachment; key[at++]=r.layout;
    }
    key[at++]=sub.pDepthStencilAttachment ? 1 : 0;
    if (sub.pDepthStencilAttachment) {
        const auto& r=*sub.pDepthStencilAttachment;
        if (r.attachment >= pass.attachmentCount ||
                (r.layout != VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL &&
                 !(immutable_depth && r.layout == VK_IMAGE_LAYOUT_GENERAL) &&
                 !(feedback_depth && !immutable_depth &&
                     r.layout == VK_IMAGE_LAYOUT_ATTACHMENT_FEEDBACK_LOOP_OPTIMAL_EXT)) || used[r.attachment] ||
                pass.pAttachments[r.attachment].initialLayout != r.layout) return false;
        used[r.attachment]=true;
        key[at++]=r.attachment; key[at++]=r.layout;
    }
    for (unsigned i=0;i<pass.attachmentCount;++i) if (!used[i]) return false;


    if (sampled_readonly_aspects && !feedback_depth) return false;
    key.back() = sampled_readonly_aspects;
    output=key; return true;
}

struct Gen5TilePassDraw {
    Gen5TilePassKey key{};
    VkCommandBuffer secondary{}, standalone{};
    VkRenderPass pass{};
    mutable VkFramebuffer framebuffer{};
    std::uint32_t width{},height{};
    bool shader_order_prefix{};
    bool lazy{};
    bool immutable_depth{};
    std::array<VkImageView,9> attachment_views{};
    std::uint32_t attachment_count{};
    std::shared_ptr<const Gen5InlineRasterPacket> inline_packet;
    VkCommandBuffer inline_token{};
    VkCommandBuffer RasterToken() const noexcept { return inline_packet ? inline_token : secondary; }
    bool Ready() const noexcept {
        return RasterToken() && (secondary || (inline_packet && inline_packet->Valid() && lazy)) && pass && width && height &&
            (lazy ? attachment_count && attachment_count <= attachment_views.size()
                  : standalone && framebuffer);
    }
};

template<class Dispatch, class Observe> bool RecordGen5InlineTilePass(const Dispatch& api,
        VkCommandBuffer command, const Gen5TilePassDraw& first,
        std::span<const Gen5TilePassDraw* const> draws, VkDevice device, Observe observe) {
    if (!command || !device || !first.Ready() || !first.inline_packet || draws.empty() ||
            draws.size() > Gen5DeferredDrawLimit || draws.front()!=&first) return false;


    for (std::size_t i=0; i<draws.size(); ++i) {
        const auto* draw=draws[i];
        if (!draw || !draw->Ready() || !draw->inline_packet || draw->key != first.key ||
                (i && draw->shader_order_prefix)) return false;
    }
    if (!first.framebuffer) {
        for (std::size_t i=0;i<first.attachment_count;++i) if (!first.attachment_views[i]) return false;
        const VkFramebufferCreateInfo info{VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO,nullptr,0,
            first.pass,first.attachment_count,first.attachment_views.data(),first.width,first.height,1};
        if (api.vkCreateFramebuffer(device,&info,nullptr,&first.framebuffer)!=VK_SUCCESS) return false;
    }
    const VkCommandBufferBeginInfo begin{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,nullptr,
        VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT,nullptr};
    if (api.vkBeginCommandBuffer(command,&begin)!=VK_SUCCESS) return false;
    observe(command,true);
    const VkRenderPassBeginInfo pass{VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO,nullptr,
        first.pass,first.framebuffer,{{0,0},{first.width,first.height}},0,nullptr};
    api.vkCmdBeginRenderPass(command,&pass,VK_SUBPASS_CONTENTS_INLINE);
#if defined(LSX4_PS5_INLINE_RASTER_STATE_CACHE)
    Gen5InlineRasterReplay replay;
    for (const auto* draw:draws) replay.Record(api,command,*draw->inline_packet);
#else
    for (const auto* draw:draws) draw->inline_packet->Record(api,command);
#endif
    api.vkCmdEndRenderPass(command);
    observe(command,false);
    return api.vkEndCommandBuffer(command)==VK_SUCCESS;
}

template<class Dispatch> void FreeGen5TilePassDraw(const Dispatch& api, VkDevice device,
        VkCommandPool pool, Gen5TilePassDraw& draw) {

    if (draw.standalone) api.vkFreeCommandBuffers(device,pool,1,&draw.standalone);
    if (draw.secondary) api.vkFreeCommandBuffers(device,pool,1,&draw.secondary);
    if (draw.lazy && draw.framebuffer) api.vkDestroyFramebuffer(device,draw.framebuffer,nullptr);
    draw={};
}

struct Gen5NoRetiredSecondary {VkCommandBuffer operator()(VkDevice,VkCommandPool)const noexcept{return {};}};
template<class Dispatch,class TakeSecondary=Gen5NoRetiredSecondary>
bool BeginGen5TilePassDraw(const Dispatch& api, VkDevice device,
        VkCommandPool pool, Gen5TilePassDraw& draw,TakeSecondary take_secondary={}) {
    if (!device || !pool || !draw.pass || (!draw.lazy && !draw.framebuffer) ||
            (draw.lazy && (!draw.attachment_count || draw.attachment_count > draw.attachment_views.size())) ||
            draw.secondary || draw.standalone)
        return false;
    const VkCommandBufferAllocateInfo primary{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
        nullptr,pool,VK_COMMAND_BUFFER_LEVEL_PRIMARY,1};
    const VkCommandBufferAllocateInfo secondary{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
        nullptr,pool,VK_COMMAND_BUFFER_LEVEL_SECONDARY,1};
    if (!draw.lazy && api.vkAllocateCommandBuffers(device,&primary,&draw.standalone) != VK_SUCCESS) {
        FreeGen5TilePassDraw(api,device,pool,draw); return false;
    }
    draw.secondary=take_secondary(device,pool);
    if (!draw.secondary && api.vkAllocateCommandBuffers(device,&secondary,&draw.secondary) != VK_SUCCESS) {
        FreeGen5TilePassDraw(api,device,pool,draw); return false;
    }


    const VkCommandBufferInheritanceInfo inheritance{VK_STRUCTURE_TYPE_COMMAND_BUFFER_INHERITANCE_INFO,
        nullptr,draw.pass,0,VK_NULL_HANDLE,VK_FALSE,0,0};



    const VkCommandBufferBeginInfo begin{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,nullptr,
        VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT | VK_COMMAND_BUFFER_USAGE_RENDER_PASS_CONTINUE_BIT |
            VK_COMMAND_BUFFER_USAGE_SIMULTANEOUS_USE_BIT,
        &inheritance};
    if (api.vkBeginCommandBuffer(draw.secondary,&begin) != VK_SUCCESS) {
        FreeGen5TilePassDraw(api,device,pool,draw); return false;
    }
    return true;
}

struct Gen5TileNoObservation {void operator()(VkCommandBuffer,bool)const noexcept {}};
template<class Dispatch,class Observe=Gen5TileNoObservation> bool RecordGen5TilePass(const Dispatch& api,
        PFN_vkCmdExecuteCommands execute, VkCommandBuffer command, const Gen5TilePassDraw& first,
        std::span<const VkCommandBuffer> secondary, VkDevice device = VK_NULL_HANDLE, Observe observe = {}) {
    if (!execute || !command || !first.Ready() || secondary.empty() ||
            secondary.size()>Gen5DeferredDrawLimit) return false;
    for (auto item:secondary) if (!item) return false;
    if (first.lazy && !first.framebuffer) {
        if (!device) return false;
        for (unsigned i=0;i<first.attachment_count;++i) if (!first.attachment_views[i]) return false;
        const VkFramebufferCreateInfo info{VK_STRUCTURE_TYPE_FRAMEBUFFER_CREATE_INFO,nullptr,0,
            first.pass,first.attachment_count,first.attachment_views.data(),first.width,first.height,1};
        if (api.vkCreateFramebuffer(device,&info,nullptr,&first.framebuffer)!=VK_SUCCESS) return false;
    }
    if (!first.framebuffer) return false;
    const VkCommandBufferBeginInfo begin{VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO,nullptr,
        VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT,nullptr};
    if (api.vkBeginCommandBuffer(command,&begin) != VK_SUCCESS) return false;
    observe(command,true);
    const VkRenderPassBeginInfo pass{VK_STRUCTURE_TYPE_RENDER_PASS_BEGIN_INFO,nullptr,
        first.pass,first.framebuffer,{{0,0},{first.width,first.height}},0,nullptr};
    api.vkCmdBeginRenderPass(command,&pass,VK_SUBPASS_CONTENTS_SECONDARY_COMMAND_BUFFERS);
    execute(command,static_cast<std::uint32_t>(secondary.size()),secondary.data());
    api.vkCmdEndRenderPass(command);
    observe(command,false);
    return api.vkEndCommandBuffer(command)==VK_SUCCESS;
}

template<class Dispatch> bool EnsureGen5TilePassStandalone(const Dispatch& api,
        VkDevice device, VkCommandPool pool, PFN_vkCmdExecuteCommands execute,
        Gen5TilePassDraw& draw) {
    if (!draw.Ready()) return false;
    if (draw.standalone) return true;
    const VkCommandBufferAllocateInfo allocation{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,
        nullptr,pool,VK_COMMAND_BUFFER_LEVEL_PRIMARY,1};
    VkCommandBuffer command{};
    if (api.vkAllocateCommandBuffers(device,&allocation,&command)!=VK_SUCCESS) return false;
    const std::array secondary{draw.secondary};
    const bool recorded =
#if defined(LSX4_PS5_INLINE_RASTER_PACKETS)
        draw.inline_packet
        ? [&] { const std::array<const Gen5TilePassDraw*,1> inline_draws{&draw};
            return RecordGen5InlineTilePass(api,command,draw,inline_draws,device,Gen5TileNoObservation{}); }()
        :
#endif
        RecordGen5TilePass(api,execute,command,draw,secondary,device);
    if (!recorded) {
        api.vkFreeCommandBuffers(device,pool,1,&command);
        return false;
    }
    draw.standalone=command;
    return true;
}

struct Gen5TilePassExpansion {
    std::array<VkCommandBuffer,2*(Gen5DeferredDrawLimit+1)> commands{};
    std::size_t count{};
    bool valid{};
    std::span<const VkCommandBuffer> Commands() const { return {commands.data(),count}; }
};




template<class Resolve,class Group> Gen5TilePassExpansion ExpandGen5TilePassCommands(
        std::span<const VkCommandBuffer> logical, Resolve&& resolve, Group&& group) {
    Gen5TilePassExpansion out;
    if (logical.empty() || logical.size()>Gen5DeferredDrawLimit+1) return out;
    for (std::size_t i=0;i<logical.size();) {
        if (!logical[i]) return {};
        const auto* first=resolve(logical[i]);
        if (!first || !first->Ready()) { out.commands[out.count++]=logical[i++]; continue; }
        std::size_t end=i+1;
        std::array<VkCommandBuffer,Gen5DeferredDrawLimit> secondary{};
        secondary[0]=first->RasterToken();
        while(end<logical.size() && end-i<secondary.size()) {
            const auto* next=resolve(logical[end]);
            if (!next || !next->Ready() || next->shader_order_prefix || next->key!=first->key ||
                    bool(next->inline_packet)!=bool(first->inline_packet)) break;
            secondary[end-i]=next->RasterToken(); ++end;
        }
        const auto merged=end-i>1 || first->lazy ? group(*first,
            std::span<const VkCommandBuffer>(secondary).first(end-i)) : VkCommandBuffer{};
        if (merged) {
            for(;i<end;++i) out.commands[out.count++]=logical[i];
            out.commands[out.count++]=merged;
        } else {

            for(;i<end;++i) {
                const auto* draw=resolve(logical[i]);
                auto standalone=draw->standalone;
                if (draw->lazy) {
                    const std::array one{draw->RasterToken()};
                    standalone=group(*draw,one);
                }


                if (!standalone) return {};
                out.commands[out.count++]=logical[i];
                out.commands[out.count++]=standalone;
            }
        }
    }
    out.valid=true; return out;
}
}
#endif
