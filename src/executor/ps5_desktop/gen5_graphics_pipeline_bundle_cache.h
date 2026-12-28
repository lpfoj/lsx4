// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <vulkan/vulkan.h>
#include <array>
#include <bit>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <functional>
#include <list>
#include <memory>
#include <new>
#include <span>
#include <string_view>
#include <type_traits>
#include <utility>
#include <vector>

namespace Lsx4::Ps5Desktop {

inline constexpr std::size_t Gen5GraphicsPipelineBundleLimit = 32;
inline constexpr std::size_t Gen5GraphicsPipelineSceneLimit = 128;
inline constexpr std::size_t Gen5GraphicsPipelineKeyBudget = 8u * 1024u * 1024u;
inline constexpr std::size_t Gen5GraphicsPipelineMaxKeyBytes = 2u * 1024u * 1024u;



struct Gen5GraphicsPipelineKey {
    VkDevice device{};
    std::uint64_t device_generation{};
    std::uint64_t hash{};
    std::vector<std::uint32_t> words;
    std::uint64_t lookup_hash{};


    std::array<std::weak_ptr<const std::vector<std::uint32_t>>, 3> module_owners;

    bool operator==(const Gen5GraphicsPipelineKey& other) const {
        return device == other.device && device_generation == other.device_generation &&
            hash == other.hash && words == other.words;
    }
    std::size_t Bytes() const { return words.capacity() * sizeof(std::uint32_t); }
};




struct Gen5GraphicsPipelineKeyInput {
    VkDevice device{};
    std::uint64_t device_generation{};
    const VkGraphicsPipelineCreateInfo* pipeline{};
    std::span<const VkShaderModuleCreateInfo> module_infos;
    std::span<const VkDescriptorSetLayoutCreateInfo> set_layouts;
    const VkPipelineLayoutCreateInfo* pipeline_layout{};
    const VkRenderPassCreateInfo* render_pass{};
    bool capture{}, instrumentation{};
    bool optimized_artifacts{};
    std::span<const std::shared_ptr<const std::vector<std::uint32_t>>> module_owners;
};

namespace Gen5GraphicsPipelineKeyDetail {
inline bool DescribesModule(const VkShaderModuleCreateInfo& module,
        const std::shared_ptr<const std::vector<std::uint32_t>>& owner) noexcept {
    return owner && module.pCode == owner->data() &&
        module.codeSize == owner->size() * sizeof(std::uint32_t);
}
inline bool SameLiveModule(const VkShaderModuleCreateInfo& module,
        const std::shared_ptr<const std::vector<std::uint32_t>>& owner,
        const std::weak_ptr<const std::vector<std::uint32_t>>& receipt) noexcept {
    if (!DescribesModule(module, owner)) return false;
    const auto previous = receipt.lock();
    return previous && previous.get() == owner.get() &&
        !previous.owner_before(owner) && !owner.owner_before(previous);
}
inline void RememberValidatedModules(const Gen5GraphicsPipelineKeyInput& input,
        Gen5GraphicsPipelineKey& key) noexcept {


    for (std::size_t i = 0; i < key.module_owners.size(); ++i) {
        if (i < input.module_infos.size() && i < input.module_owners.size() &&
                DescribesModule(input.module_infos[i], input.module_owners[i]))
            key.module_owners[i] = input.module_owners[i];
        else key.module_owners[i].reset();
    }
}
struct Writer {
    std::vector<std::uint32_t> words;
    const std::vector<std::uint32_t>* expected{};
    std::size_t cursor{}, deferred_count{};
    struct Deferred { std::span<const std::uint32_t> source, expected; bool same_live_owner{}; };
    std::array<Deferred, 3> deferred{};
    bool valid{true};
    bool fingerprint_only{};
    std::size_t logical_words{};
    std::uint64_t lookup_hash{1469598103934665603ull};
    void Mix(std::uint32_t value) { lookup_hash = (lookup_hash ^ value) * 1099511628211ull; }
    void U(std::uint32_t value) {
        if (!valid) return;
        if (expected) {
            if (cursor >= expected->size() || (*expected)[cursor++] != value) valid = false;
            return;
        }
        if (logical_words == Gen5GraphicsPipelineMaxKeyBytes / 4u) { valid = false; return; }
        ++logical_words;


        Mix(logical_words == 2u ? 0u : value);
        if (fingerprint_only) return;
        words.push_back(value);
    }
    void F(float value) { U(std::bit_cast<std::uint32_t>(value)); }
    void Words(std::span<const std::uint32_t> source, bool same_live_owner = false) {
        if (!valid) return;
        if (expected) {
            if (cursor > expected->size() || source.size() > expected->size() - cursor ||
                    deferred_count == deferred.size()) { valid = false; return; }


            deferred[deferred_count++] = {source, std::span(*expected).subspan(cursor, source.size()), same_live_owner};
            cursor += source.size();
            return;
        }
        if (source.size() > Gen5GraphicsPipelineMaxKeyBytes / 4u - logical_words) {
            valid = false; return;
        }
        logical_words += source.size();
        Mix(0x53505631u); Mix(static_cast<std::uint32_t>(source.size()));
        if (!source.empty()) for (unsigned i = 0; i < 8; ++i)
            Mix(source[(source.size() - 1u) * i / 7u]);
        if (fingerprint_only) return;
        words.insert(words.end(), source.begin(), source.end());
    }
    bool Matches() const noexcept {
        if (!expected || !valid || cursor != expected->size()) return false;
        for (std::size_t i = 0; i < deferred_count; ++i)
            if (!deferred[i].same_live_owner && std::memcmp(deferred[i].source.data(), deferred[i].expected.data(),
                    deferred[i].source.size_bytes()) != 0) return false;
        return true;
    }
    template<class T> bool Array(std::uint32_t count, const T* pointer, std::uint32_t limit) {
        U(count); return count <= limit && (count == 0 || pointer != nullptr);
    }
    void Reference(const VkAttachmentReference& r) { U(r.attachment); U(r.layout); }
    void Stencil(const VkStencilOpState& s, std::uint32_t dynamic) {
        U(s.failOp); U(s.passOp); U(s.depthFailOp); U(s.compareOp);
        if (!(dynamic & (1u << VK_DYNAMIC_STATE_STENCIL_COMPARE_MASK))) U(s.compareMask);
        if (!(dynamic & (1u << VK_DYNAMIC_STATE_STENCIL_WRITE_MASK))) U(s.writeMask);
        if (!(dynamic & (1u << VK_DYNAMIC_STATE_STENCIL_REFERENCE))) U(s.reference);
    }
};
inline std::uint64_t Hash(std::span<const std::uint32_t> words) {
    const auto bytes = words.empty() ? std::string_view{} :
        std::string_view(reinterpret_cast<const char*>(words.data()), words.size_bytes());
    return std::hash<std::string_view>{}(bytes);
}
}




inline bool SetGen5GraphicsPipelineArtifactPolicy(Gen5GraphicsPipelineKey& key, bool optimized) {
    if (key.words.size() < 2 || key.words[0] != 3 || key.words[1] > 1) return false;
    if (key.words[1] != std::uint32_t(optimized)) {
        key.words[1] = std::uint32_t(optimized);
        key.hash = Gen5GraphicsPipelineKeyDetail::Hash(key.words);
    }
    return true;
}







inline bool MakeGen5GraphicsPipelineKey(const Gen5GraphicsPipelineKeyInput& input,
                                        Gen5GraphicsPipelineKey& output,
                                        const Gen5GraphicsPipelineKey* compare = nullptr,
                                        bool fingerprint_only = false) {
    using namespace Gen5GraphicsPipelineKeyDetail;
    if (!input.device || !input.device_generation || input.capture || input.instrumentation ||
        !input.pipeline || !input.pipeline_layout || !input.render_pass) return false;
    if (compare && (compare->device != input.device ||
            compare->device_generation != input.device_generation || compare->words.empty() ||
            compare->words.size() > Gen5GraphicsPipelineMaxKeyBytes / 4u)) return false;
    const auto& p = *input.pipeline;
    const auto& layout = *input.pipeline_layout;
    const auto& pass = *input.render_pass;
    if (p.sType != VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO ||
        (p.flags & ~VK_PIPELINE_CREATE_DEPTH_STENCIL_ATTACHMENT_FEEDBACK_LOOP_BIT_EXT) ||
        p.basePipelineHandle || p.basePipelineIndex != -1 || p.pTessellationState ||
        p.stageCount < 2 || p.stageCount > 3 || !p.pStages || input.module_infos.size() != p.stageCount ||
        !p.pVertexInputState || !p.pInputAssemblyState || !p.pViewportState || !p.pRasterizationState ||
        !p.pMultisampleState || !p.pColorBlendState ||
        layout.sType != VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO || layout.pNext ||
        layout.setLayoutCount != input.set_layouts.size() || layout.setLayoutCount != 2 ||
        !layout.pSetLayouts || layout.pushConstantRangeCount > 16 ||
        (layout.pushConstantRangeCount && !layout.pPushConstantRanges) ||
        pass.sType != VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO || pass.pNext ||
        pass.attachmentCount > 9 || (pass.attachmentCount && !pass.pAttachments) ||
        pass.subpassCount != 1 || !pass.pSubpasses || pass.dependencyCount > 16 ||
        (pass.dependencyCount && !pass.pDependencies)) return false;
    std::uint32_t dynamic{};
    if (p.pDynamicState) {
        const auto& d = *p.pDynamicState;
        if (d.sType != VK_STRUCTURE_TYPE_PIPELINE_DYNAMIC_STATE_CREATE_INFO || d.pNext || d.flags ||
            !d.dynamicStateCount || d.dynamicStateCount > 8 || !d.pDynamicStates) return false;
        for (std::uint32_t i = 0; i < d.dynamicStateCount; ++i) {
            const auto state = d.pDynamicStates[i];
            switch (state) {
            case VK_DYNAMIC_STATE_VIEWPORT: case VK_DYNAMIC_STATE_SCISSOR:
            case VK_DYNAMIC_STATE_LINE_WIDTH: case VK_DYNAMIC_STATE_DEPTH_BIAS:
            case VK_DYNAMIC_STATE_BLEND_CONSTANTS: case VK_DYNAMIC_STATE_STENCIL_COMPARE_MASK:
            case VK_DYNAMIC_STATE_STENCIL_WRITE_MASK: case VK_DYNAMIC_STATE_STENCIL_REFERENCE: break;
            default: return false;
            }
            const auto bit = 1u << state;
            if (dynamic & bit) return false;
            dynamic |= bit;
        }
    }
    try {
        Writer w;
        w.fingerprint_only = fingerprint_only;
        if (compare) w.expected = &compare->words;
        std::size_t expected_words = 256;
        for (const auto& module : input.module_infos) {
            if (module.codeSize % sizeof(std::uint32_t) ||
                module.codeSize / sizeof(std::uint32_t) >
                    Gen5GraphicsPipelineMaxKeyBytes / sizeof(std::uint32_t) - expected_words) return false;
            expected_words += module.codeSize / sizeof(std::uint32_t);
        }
        if (!compare && !fingerprint_only) w.words.reserve(expected_words);
        w.U(3);
        w.U(input.optimized_artifacts);
        w.U(dynamic);
        w.U(p.flags); w.U(p.subpass); w.U(std::uint32_t(p.basePipelineIndex));
        w.U(p.pNext != nullptr);
        if (p.pNext) {
            const auto* rate = static_cast<const VkPipelineFragmentShadingRateStateCreateInfoKHR*>(p.pNext);
            if (rate->sType != VK_STRUCTURE_TYPE_PIPELINE_FRAGMENT_SHADING_RATE_STATE_CREATE_INFO_KHR ||
                rate->pNext) return false;
            w.U(rate->sType); w.U(rate->fragmentSize.width); w.U(rate->fragmentSize.height);
            for (const auto op : rate->combinerOps) w.U(op);
        }
        w.U(p.stageCount);
        for (std::size_t i = 0; i < p.stageCount; ++i) {
            const auto& stage = p.pStages[i]; const auto& module = input.module_infos[i];
            if (stage.sType != VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO || stage.pNext ||
                stage.pSpecializationInfo || !stage.pName || std::strcmp(stage.pName, "main") != 0 ||
                stage.stage != (i == 0 ? VK_SHADER_STAGE_VERTEX_BIT :
                    i == 1 ? VK_SHADER_STAGE_FRAGMENT_BIT : VK_SHADER_STAGE_GEOMETRY_BIT) ||
                module.sType != VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO || module.pNext ||
                !module.pCode || !module.codeSize || module.codeSize % 4u ||
                module.codeSize > Gen5GraphicsPipelineMaxKeyBytes) return false;
            w.U(stage.flags); w.U(stage.stage); w.U(module.flags);
            w.U(static_cast<std::uint32_t>(module.codeSize / 4u));
            const bool same_live_owner = compare && i < input.module_owners.size() &&
                SameLiveModule(module, input.module_owners[i], compare->module_owners[i]);
            w.Words({module.pCode, module.codeSize / 4u}, same_live_owner);
            if (!w.valid) return false;
        }
        w.U(layout.flags); w.U(layout.setLayoutCount);
        for (const auto& set : input.set_layouts) {
            if (set.sType != VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO || set.pNext ||
                !w.Array(set.bindingCount, set.pBindings, 256)) return false;
            w.U(set.flags);
            for (std::uint32_t i = 0; i < set.bindingCount; ++i) {
                const auto& b = set.pBindings[i];
                if (b.pImmutableSamplers) return false;
                w.U(b.binding); w.U(b.descriptorType); w.U(b.descriptorCount); w.U(b.stageFlags);
            }
        }
        w.U(layout.pushConstantRangeCount);
        for (std::uint32_t i = 0; i < layout.pushConstantRangeCount; ++i) {
            const auto& r = layout.pPushConstantRanges[i]; w.U(r.stageFlags); w.U(r.offset); w.U(r.size);
        }
        w.U(pass.flags); w.U(pass.attachmentCount);
        for (std::uint32_t i = 0; i < pass.attachmentCount; ++i) {
            const auto& a = pass.pAttachments[i];
            w.U(a.flags); w.U(a.format); w.U(a.samples); w.U(a.loadOp); w.U(a.storeOp);
            w.U(a.stencilLoadOp); w.U(a.stencilStoreOp); w.U(a.initialLayout); w.U(a.finalLayout);
        }
        w.U(pass.subpassCount);
        for (std::uint32_t i = 0; i < pass.subpassCount; ++i) {
            const auto& s = pass.pSubpasses[i];
            w.U(s.flags); w.U(s.pipelineBindPoint);
            if (!w.Array(s.inputAttachmentCount, s.pInputAttachments, 16)) return false;
            for (std::uint32_t j = 0; j < s.inputAttachmentCount; ++j) w.Reference(s.pInputAttachments[j]);
            if (!w.Array(s.colorAttachmentCount, s.pColorAttachments, 8)) return false;
            for (std::uint32_t j = 0; j < s.colorAttachmentCount; ++j) w.Reference(s.pColorAttachments[j]);
            w.U(s.pResolveAttachments != nullptr);
            if (s.pResolveAttachments) for (std::uint32_t j = 0; j < s.colorAttachmentCount; ++j)
                w.Reference(s.pResolveAttachments[j]);
            w.U(s.pDepthStencilAttachment != nullptr);
            if (s.pDepthStencilAttachment) w.Reference(*s.pDepthStencilAttachment);
            if (!w.Array(s.preserveAttachmentCount, s.pPreserveAttachments, 16)) return false;
            for (std::uint32_t j = 0; j < s.preserveAttachmentCount; ++j) w.U(s.pPreserveAttachments[j]);
        }
        w.U(pass.dependencyCount);
        for (std::uint32_t i = 0; i < pass.dependencyCount; ++i) {
            const auto& d = pass.pDependencies[i];
            w.U(d.srcSubpass); w.U(d.dstSubpass); w.U(d.srcStageMask); w.U(d.dstStageMask);
            w.U(d.srcAccessMask); w.U(d.dstAccessMask); w.U(d.dependencyFlags);
        }
        const auto& vertex = *p.pVertexInputState;
        if (vertex.sType != VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO || vertex.pNext ||
            !w.Array(vertex.vertexBindingDescriptionCount, vertex.pVertexBindingDescriptions, 64) ||
            !w.Array(vertex.vertexAttributeDescriptionCount, vertex.pVertexAttributeDescriptions, 64)) return false;
        w.U(vertex.flags);
        for (std::uint32_t i = 0; i < vertex.vertexBindingDescriptionCount; ++i) {
            const auto& b = vertex.pVertexBindingDescriptions[i]; w.U(b.binding); w.U(b.stride); w.U(b.inputRate);
        }
        for (std::uint32_t i = 0; i < vertex.vertexAttributeDescriptionCount; ++i) {
            const auto& a = vertex.pVertexAttributeDescriptions[i]; w.U(a.location); w.U(a.binding); w.U(a.format); w.U(a.offset);
        }
        const auto& assembly = *p.pInputAssemblyState;
        if (assembly.sType != VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO || assembly.pNext) return false;
        w.U(assembly.flags); w.U(assembly.topology); w.U(assembly.primitiveRestartEnable);
        const auto& viewport = *p.pViewportState;
        if (viewport.sType != VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO || viewport.pNext ||
            viewport.viewportCount > 16 || viewport.scissorCount > 16 ||
            (!(dynamic & (1u << VK_DYNAMIC_STATE_VIEWPORT)) && viewport.viewportCount && !viewport.pViewports) ||
            (!(dynamic & (1u << VK_DYNAMIC_STATE_SCISSOR)) && viewport.scissorCount && !viewport.pScissors)) return false;
        w.U(viewport.viewportCount); w.U(viewport.scissorCount);
        w.U(viewport.flags);
        if (!(dynamic & (1u << VK_DYNAMIC_STATE_VIEWPORT))) for (std::uint32_t i = 0; i < viewport.viewportCount; ++i) {
            const auto& v = viewport.pViewports[i]; w.F(v.x); w.F(v.y); w.F(v.width); w.F(v.height); w.F(v.minDepth); w.F(v.maxDepth);
        }
        if (!(dynamic & (1u << VK_DYNAMIC_STATE_SCISSOR))) for (std::uint32_t i = 0; i < viewport.scissorCount; ++i) {
            const auto& r = viewport.pScissors[i]; w.U(std::uint32_t(r.offset.x)); w.U(std::uint32_t(r.offset.y)); w.U(r.extent.width); w.U(r.extent.height);
        }
        const auto& raster = *p.pRasterizationState;
        if (raster.sType != VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO || raster.pNext) return false;
        w.U(raster.flags); w.U(raster.depthClampEnable); w.U(raster.rasterizerDiscardEnable); w.U(raster.polygonMode);
        w.U(raster.cullMode); w.U(raster.frontFace); w.U(raster.depthBiasEnable);
        if (!(dynamic & (1u << VK_DYNAMIC_STATE_DEPTH_BIAS))) {
            w.F(raster.depthBiasConstantFactor); w.F(raster.depthBiasClamp); w.F(raster.depthBiasSlopeFactor);
        }
        if (!(dynamic & (1u << VK_DYNAMIC_STATE_LINE_WIDTH))) w.F(raster.lineWidth);
        const auto& sample = *p.pMultisampleState;
        const auto samples = std::uint32_t(sample.rasterizationSamples);
        if (sample.sType != VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO || sample.pNext ||
            !samples || samples > 64 || (samples & (samples - 1u))) return false;
        w.U(sample.flags); w.U(samples); w.U(sample.sampleShadingEnable); w.F(sample.minSampleShading);
        w.U(sample.pSampleMask != nullptr);
        if (sample.pSampleMask) for (std::uint32_t i = 0; i < (samples + 31u) / 32u; ++i) w.U(sample.pSampleMask[i]);
        w.U(sample.alphaToCoverageEnable); w.U(sample.alphaToOneEnable);
        w.U(p.pDepthStencilState != nullptr);
        if (p.pDepthStencilState) {
            const auto& d = *p.pDepthStencilState;
            if (d.sType != VK_STRUCTURE_TYPE_PIPELINE_DEPTH_STENCIL_STATE_CREATE_INFO || d.pNext) return false;
            w.U(d.flags); w.U(d.depthTestEnable); w.U(d.depthWriteEnable); w.U(d.depthCompareOp);
            w.U(d.depthBoundsTestEnable); w.U(d.stencilTestEnable); w.Stencil(d.front, dynamic); w.Stencil(d.back, dynamic);
            w.F(d.minDepthBounds); w.F(d.maxDepthBounds);
        }
        const auto& blend = *p.pColorBlendState;
        if (blend.sType != VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO || blend.pNext ||
            !w.Array(blend.attachmentCount, blend.pAttachments, 8)) return false;
        w.U(blend.flags); w.U(blend.logicOpEnable); w.U(blend.logicOp);
        for (std::uint32_t i = 0; i < blend.attachmentCount; ++i) {
            const auto& a = blend.pAttachments[i]; w.U(a.blendEnable); w.U(a.srcColorBlendFactor); w.U(a.dstColorBlendFactor);
            w.U(a.colorBlendOp); w.U(a.srcAlphaBlendFactor); w.U(a.dstAlphaBlendFactor); w.U(a.alphaBlendOp); w.U(a.colorWriteMask);
        }
        if (!(dynamic & (1u << VK_DYNAMIC_STATE_BLEND_CONSTANTS)))
            for (const auto value : blend.blendConstants) w.F(value);
        if (compare) return w.Matches();
        if (!w.valid || w.words.capacity() * 4u > Gen5GraphicsPipelineMaxKeyBytes) return false;
        Gen5GraphicsPipelineKey key{input.device, input.device_generation,
            fingerprint_only ? w.lookup_hash : Hash(w.words), std::move(w.words)};
        key.lookup_hash = w.lookup_hash;
        if (!fingerprint_only) RememberValidatedModules(input, key);
        output = std::move(key); return true;
    } catch (const std::bad_alloc&) { return false; }
}



inline bool MatchesGen5GraphicsPipelineKey(const Gen5GraphicsPipelineKeyInput& input,
        const Gen5GraphicsPipelineKey& expected) {
    Gen5GraphicsPipelineKey unused;
    return MakeGen5GraphicsPipelineKey(input, unused, &expected);
}

struct Gen5GraphicsPipelineBundle {
    VkDevice device{};
    std::uint64_t device_generation{};
    VkPipeline pipeline{};
    VkPipelineLayout pipeline_layout{};
    std::array<VkDescriptorSetLayout, 2> set_layouts{};
    VkRenderPass render_pass{};
    std::array<VkShaderModule, 3> modules{};
    bool Complete() const {
        return device && device_generation && pipeline && pipeline_layout &&
            set_layouts[0] && set_layouts[1] && render_pass && modules[0] && modules[1];
    }
};
using Gen5GraphicsPipelineBundlePin = std::shared_ptr<const Gen5GraphicsPipelineBundle>;





template<class Destroy>
bool OwnGen5GraphicsPipelineBundle(Gen5GraphicsPipelineBundle& raw,
        Destroy&& destroy, Gen5GraphicsPipelineBundlePin& output) {
    using D = std::decay_t<Destroy>;
    static_assert(std::is_nothrow_invocable_v<D&, Gen5GraphicsPipelineBundle&>);
    static_assert(std::is_nothrow_constructible_v<D, Destroy&&>);
    static_assert(std::is_nothrow_move_constructible_v<D>);
    if (output || !raw.Complete()) return false;
    struct Owner {
        Gen5GraphicsPipelineBundle resource;
        D destroy;
        Owner(const Gen5GraphicsPipelineBundle& r, D d) : resource(r), destroy(std::move(d)) {}
        ~Owner() { destroy(resource); }
    };
    try {
        auto owner = std::make_shared<Owner>(raw, std::forward<Destroy>(destroy));
        raw = {};
        output = Gen5GraphicsPipelineBundlePin(owner, &owner->resource);
        return true;
    } catch (const std::bad_alloc&) { return false; }
}








class Gen5GraphicsPipelineBundleCache {
public:
    struct Statistics { std::uint64_t requests{}, hits{}, misses{}, insertions{}, evictions{}, rejections{}, recent_requests{}, recent_hits{}, fingerprint_requests{}, fingerprint_hits{}; } stats;
    explicit Gen5GraphicsPipelineBundleCache(std::size_t budget = Gen5GraphicsPipelineKeyBudget,
        std::size_t limit = Gen5GraphicsPipelineBundleLimit,
        std::size_t ceiling = Gen5GraphicsPipelineBundleLimit)
        : budget_(budget < Gen5GraphicsPipelineKeyBudget ? budget : Gen5GraphicsPipelineKeyBudget),
          limit_(limit < ceiling ? limit : ceiling),
          ceiling_(ceiling < Gen5GraphicsPipelineSceneLimit ? ceiling : Gen5GraphicsPipelineSceneLimit) {
        if (limit_ > ceiling_) limit_ = ceiling_;
    }
    void SetEntryLimit(std::size_t limit) {
        limit_ = limit < ceiling_ ? limit : ceiling_;
        Trim();
    }
    std::size_t EntryLimit() const { return limit_; }
    Gen5GraphicsPipelineBundlePin FindFingerprintCompared(const Gen5GraphicsPipelineKeyInput& input) {
        ++stats.fingerprint_requests;
        Gen5GraphicsPipelineKey candidate;
        if (!MakeGen5GraphicsPipelineKey(input, candidate, nullptr, true)) return {};
        for (auto i = entries_.begin(); i != entries_.end(); ++i) {


            if (i->key.lookup_hash != candidate.lookup_hash ||
                    !MatchesGen5GraphicsPipelineKey(input, i->key)) continue;
            Gen5GraphicsPipelineKeyDetail::RememberValidatedModules(input, i->key);
            entries_.splice(entries_.begin(), entries_, i);
            ++stats.fingerprint_hits; ++stats.requests; ++stats.hits;
            return entries_.front().pin;
        }
        return {};
    }
    Gen5GraphicsPipelineBundlePin FindRecentCompared(const Gen5GraphicsPipelineKeyInput& input) {
        ++stats.recent_requests;
        std::size_t tried{};
        for (auto i = entries_.begin(); i != entries_.end() && tried < 4u; ++i, ++tried) {
            if (!MatchesGen5GraphicsPipelineKey(input, i->key)) continue;
            Gen5GraphicsPipelineKeyDetail::RememberValidatedModules(input, i->key);
            entries_.splice(entries_.begin(), entries_, i);
            ++stats.recent_hits; ++stats.requests; ++stats.hits;
            return entries_.front().pin;
        }
        return {};
    }
    Gen5GraphicsPipelineBundlePin Find(const Gen5GraphicsPipelineKey& key) {
        ++stats.requests;
        for (auto i = entries_.begin(); i != entries_.end(); ++i) if (i->key == key) {
            entries_.splice(entries_.begin(), entries_, i); ++stats.hits; return entries_.front().pin;
        }
        ++stats.misses; return {};
    }
    bool Insert(const Gen5GraphicsPipelineKey& key, const Gen5GraphicsPipelineBundlePin& pin) {
        const auto bytes = key.Bytes();
        if (!pin || !pin->Complete() || pin->device != key.device ||
            pin->device_generation != key.device_generation || !bytes || bytes > budget_ ||
            bytes > Gen5GraphicsPipelineMaxKeyBytes || !limit_) { ++stats.rejections; return false; }
        for (const auto& entry : entries_) if (entry.key == key) { ++stats.rejections; return false; }
        try { entries_.push_front({key, pin}); }
        catch (const std::bad_alloc&) { ++stats.rejections; return false; }
        const auto retained = entries_.front().key.Bytes();
        if (retained > budget_ || retained > Gen5GraphicsPipelineMaxKeyBytes) {
            entries_.pop_front(); ++stats.rejections; return false;
        }
        bytes_ += retained; ++stats.insertions;
        Trim();
        return true;
    }
    void Clear() { entries_.clear(); bytes_ = 0; }
    std::size_t Count() const { return entries_.size(); }
    std::size_t KeyBytes() const { return bytes_; }
private:
    struct Entry { Gen5GraphicsPipelineKey key; Gen5GraphicsPipelineBundlePin pin; };
    void Trim() {
        while (entries_.size() > limit_ || bytes_ > budget_) {
            bytes_ -= entries_.back().key.Bytes(); entries_.pop_back(); ++stats.evictions;
        }
    }
    std::list<Entry> entries_;
    std::size_t budget_{}, limit_{}, ceiling_{}, bytes_{};
};

}
