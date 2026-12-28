// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#if defined(LSX4_PS5_DESKTOP_PATH)
#include <vulkan/vulkan.h>
#include <array>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <cstring>

namespace Lsx4::Ps5Desktop {



struct Gen5InlineRasterPacket {
    static constexpr std::size_t MaxVertexBindings = 32;
    static constexpr std::size_t MaxPushBytes = 1024;
    struct Push {
        std::uint32_t offset{}, size{};
        std::array<std::uint8_t, MaxPushBytes> bytes{};
        bool Valid() const noexcept {
            return size <= bytes.size() && !(size % 4) && !(offset % 4) &&
                offset <= UINT32_MAX - size;
        }
    };
    VkPipeline pipeline{};
    VkPipelineLayout layout{};
    std::array<VkDescriptorSet, 2> sets{};
    std::array<Push, 2> pushes{};
    VkViewport viewport{};
    VkRect2D scissor{};
    float line_width{}, bias_constant{}, bias_clamp{}, bias_slope{};
    std::array<float, 4> blend{};
    VkStencilOpState front{}, back{};
    std::array<VkBuffer, MaxVertexBindings> vertices{};
    std::array<VkDeviceSize, MaxVertexBindings> vertex_offsets{};
    std::uint32_t vertex_bindings{};
    VkBuffer index{};
    VkDeviceSize index_offset{};
    VkIndexType index_type{VK_INDEX_TYPE_UINT16};
    std::uint32_t count{}, instances{};
    std::int32_t base_vertex{};
    bool indexed{};
    bool Valid() const noexcept {
        if (!pipeline || !layout || !instances || vertex_bindings > vertices.size() ||
                !pushes[0].Valid() || !pushes[1].Valid()) return false;
        for (std::size_t i=0; i<vertex_bindings; ++i) if (!vertices[i]) return false;
        return !indexed || (index && (index_type == VK_INDEX_TYPE_UINT16 || index_type == VK_INDEX_TYPE_UINT32));
    }
    template<class Dispatch> void Record(const Dispatch& api, VkCommandBuffer command) const {


        api.vkCmdBindPipeline(command, VK_PIPELINE_BIND_POINT_GRAPHICS, pipeline);
        api.vkCmdSetViewport(command, 0, 1, &viewport);
        api.vkCmdSetScissor(command, 0, 1, &scissor);
        api.vkCmdSetLineWidth(command, line_width);
        api.vkCmdSetDepthBias(command, bias_constant, bias_clamp, bias_slope);
        api.vkCmdSetBlendConstants(command, blend.data());
        for (const auto face : {VK_STENCIL_FACE_FRONT_BIT, VK_STENCIL_FACE_BACK_BIT}) {
            const auto& state = face == VK_STENCIL_FACE_FRONT_BIT ? front : back;
            api.vkCmdSetStencilCompareMask(command, face, state.compareMask);
            api.vkCmdSetStencilWriteMask(command, face, state.writeMask);
            api.vkCmdSetStencilReference(command, face, state.reference);
        }
        for (std::uint32_t i=0; i<sets.size(); ++i) {
            if (sets[i]) api.vkCmdBindDescriptorSets(command, VK_PIPELINE_BIND_POINT_GRAPHICS,
                layout, i, 1, &sets[i], 0, nullptr);
            if (pushes[i].size) api.vkCmdPushConstants(command, layout,
                i == 0 ? VK_SHADER_STAGE_VERTEX_BIT : VK_SHADER_STAGE_FRAGMENT_BIT,
                pushes[i].offset, pushes[i].size, pushes[i].bytes.data());
        }
        for (std::uint32_t i=0; i<vertex_bindings; ++i)
            api.vkCmdBindVertexBuffers(command, i, 1, &vertices[i], &vertex_offsets[i]);
        if (indexed) {
            api.vkCmdBindIndexBuffer(command, index, index_offset, index_type);
            api.vkCmdDrawIndexed(command, count, instances, 0, base_vertex, 0);
        } else api.vkCmdDraw(command, count, instances, 0, 0);
    }
};

#if defined(LSX4_PS5_INLINE_RASTER_STATE_CACHE)





class Gen5InlineRasterReplay {
    const Gen5InlineRasterPacket* previous{};
    static bool Same(float a, float b) noexcept {
        return std::bit_cast<std::uint32_t>(a)==std::bit_cast<std::uint32_t>(b);
    }
    static bool Same(const VkViewport& a, const VkViewport& b) noexcept {
        return Same(a.x,b.x) && Same(a.y,b.y) && Same(a.width,b.width) &&
            Same(a.height,b.height) && Same(a.minDepth,b.minDepth) && Same(a.maxDepth,b.maxDepth);
    }
    static bool Same(const VkRect2D& a, const VkRect2D& b) noexcept {
        return a.offset.x==b.offset.x && a.offset.y==b.offset.y &&
            a.extent.width==b.extent.width && a.extent.height==b.extent.height;
    }
public:
    template<class Dispatch> void Record(const Dispatch& api, VkCommandBuffer command,
            const Gen5InlineRasterPacket& draw) {
        const auto* old=previous;
        if (!old || old->pipeline!=draw.pipeline)
            api.vkCmdBindPipeline(command,VK_PIPELINE_BIND_POINT_GRAPHICS,draw.pipeline);
        if (!old || !Same(old->viewport,draw.viewport)) api.vkCmdSetViewport(command,0,1,&draw.viewport);
        if (!old || !Same(old->scissor,draw.scissor)) api.vkCmdSetScissor(command,0,1,&draw.scissor);
        if (!old || !Same(old->line_width,draw.line_width)) api.vkCmdSetLineWidth(command,draw.line_width);
        if (!old || !Same(old->bias_constant,draw.bias_constant) || !Same(old->bias_clamp,draw.bias_clamp) ||
                !Same(old->bias_slope,draw.bias_slope))
            api.vkCmdSetDepthBias(command,draw.bias_constant,draw.bias_clamp,draw.bias_slope);
        bool blend_changed=!old;
        if (old) for (std::size_t i=0;i<draw.blend.size();++i)
            blend_changed=blend_changed || !Same(old->blend[i],draw.blend[i]);
        if (blend_changed) api.vkCmdSetBlendConstants(command,draw.blend.data());
        for (const auto face:{VK_STENCIL_FACE_FRONT_BIT,VK_STENCIL_FACE_BACK_BIT}) {
            const auto& state=face==VK_STENCIL_FACE_FRONT_BIT?draw.front:draw.back;
            const auto* prior=!old?nullptr:face==VK_STENCIL_FACE_FRONT_BIT?&old->front:&old->back;
            if (!prior || prior->compareMask!=state.compareMask)
                api.vkCmdSetStencilCompareMask(command,face,state.compareMask);
            if (!prior || prior->writeMask!=state.writeMask)
                api.vkCmdSetStencilWriteMask(command,face,state.writeMask);
            if (!prior || prior->reference!=state.reference)
                api.vkCmdSetStencilReference(command,face,state.reference);
        }



        const bool layout_changed=!old || old->layout!=draw.layout;
        for (std::uint32_t i=0;i<draw.sets.size();++i) {
            if (draw.sets[i] && (layout_changed || old->sets[i]!=draw.sets[i]))
                api.vkCmdBindDescriptorSets(command,VK_PIPELINE_BIND_POINT_GRAPHICS,
                    draw.layout,i,1,&draw.sets[i],0,nullptr);
            const auto& push=draw.pushes[i];
            if (push.size && (layout_changed || old->pushes[i].offset!=push.offset ||
                    old->pushes[i].size!=push.size ||
                    std::memcmp(old->pushes[i].bytes.data(),push.bytes.data(),push.size)!=0))
                api.vkCmdPushConstants(command,draw.layout,
                    i==0?VK_SHADER_STAGE_VERTEX_BIT:VK_SHADER_STAGE_FRAGMENT_BIT,
                    push.offset,push.size,push.bytes.data());
        }
        bool vertices_changed=!old || old->vertex_bindings!=draw.vertex_bindings;
        if (old && !vertices_changed) for (std::size_t i=0;i<draw.vertex_bindings;++i)
            vertices_changed=vertices_changed || old->vertices[i]!=draw.vertices[i] ||
                old->vertex_offsets[i]!=draw.vertex_offsets[i];
        if (vertices_changed && draw.vertex_bindings)
            api.vkCmdBindVertexBuffers(command,0,draw.vertex_bindings,draw.vertices.data(),draw.vertex_offsets.data());
        if (draw.indexed) {
            if (!old || !old->indexed || old->index!=draw.index || old->index_offset!=draw.index_offset ||
                    old->index_type!=draw.index_type)
                api.vkCmdBindIndexBuffer(command,draw.index,draw.index_offset,draw.index_type);
            api.vkCmdDrawIndexed(command,draw.count,draw.instances,0,draw.base_vertex,0);
        } else api.vkCmdDraw(command,draw.count,draw.instances,0,0);
        previous=&draw;
    }
};
#endif
}
#endif
