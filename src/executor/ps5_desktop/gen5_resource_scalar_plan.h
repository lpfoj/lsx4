// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include "graphics/shader/recompiler/ScalarProvenance.h"
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <optional>
#include <type_traits>
#include <utility>
#include <vector>

namespace Lsx4::Ps5Desktop {






class Gen5ResourceScalarPlan {
    using Program = Libs::Graphics::ShaderRecompiler::IR::Program;
    Program program_;
    std::size_t bytes_{};
public:
    static constexpr std::size_t MaxBytes = 1024u * 1024u;
    const Program& ProgramView() const noexcept { return program_; }
    std::size_t Bytes() const noexcept { return bytes_; }

    static std::optional<Gen5ResourceScalarPlan> Build(const Program& source) {
        namespace IR = Libs::Graphics::ShaderRecompiler::IR;
        const auto count = source.provenance.values.size();
        if (!source.srt_plan_complete || !source.resource_tracking_complete ||
                count < 2 || count > 65536u || source.provenance.descriptors.size() > 4096u ||
                source.srt.reads.size() > 16384u || source.srt.dynamic_reads.size() > 16384u ||
                source.srt.dynamic_sources.size() > 4096u ||
                source.provenance.values[0].op != IR::ScalarValueOp::Undefined ||
                source.provenance.values[1].op != IR::ScalarValueOp::Unknown ||
                source.info.buffers.size() > 32u || source.info.images.size() > 32u ||
                source.info.samplers.size() > 32u || source.info.addresses.size() > 32u ||
                source.bindings.user_data_registers.size() > 64u) return {};

        std::vector<std::uint32_t> map(count, UINT32_MAX), pending;
        const auto admit = [&](std::uint32_t id) {
            if (id >= count) return false;
            if (map[id] == UINT32_MAX) {
                map[id] = 0; pending.push_back(id);
            }
            return true;
        };
        admit(0); admit(1);
        for (const auto& descriptor : source.provenance.descriptors) {
            if (descriptor.dword_count > descriptor.dwords.size()) return {};
            for (std::uint32_t i = 0; i < descriptor.dword_count; ++i)
                if (!admit(descriptor.dwords[i])) return {};
        }
        for (const auto& read : source.srt.reads) if (!admit(read.value)) return {};
        for (const auto id : source.srt.dynamic_reads) if (!admit(id)) return {};
        std::size_t phi_words{};
        for (std::size_t at = 0; at < pending.size(); ++at) {
            const auto& node = source.provenance.values[pending[at]];
            if (node.op == IR::ScalarValueOp::Phi) {
                if (node.phi_args.size() > 65536u - phi_words) return {};
                phi_words += node.phi_args.size();
                for (const auto id : node.phi_args) if (!admit(id)) return {};
            } else {
                const auto arguments = IR::ScalarValueArgCount(node.op);
                if (arguments > node.args.size()) return {};
                for (std::uint32_t i = 0; i < arguments; ++i)
                    if (!admit(node.args[i])) return {};
            }
        }

        if (pending.size() * 4u >= count * 3u) return {};
        std::sort(pending.begin(), pending.end());
        for (std::size_t i = 0; i < pending.size(); ++i)
            map[pending[i]] = static_cast<std::uint32_t>(i);

        Gen5ResourceScalarPlan result;
        auto& next = result.program_;
        next.stage = source.stage; next.shader_hash = source.shader_hash;
        next.user_data_base = source.user_data_base;
        next.user_data_count = source.user_data_count;
        next.srt_plan_complete = source.srt_plan_complete;
        next.resource_tracking_complete = source.resource_tracking_complete;
        next.binding_layout_complete = source.binding_layout_complete;
        next.bindings.user_data_registers = source.bindings.user_data_registers;
        next.info.buffers = source.info.buffers; next.info.images = source.info.images;
        next.info.samplers = source.info.samplers; next.info.addresses = source.info.addresses;
        next.srt = source.srt;
        next.provenance.descriptors = source.provenance.descriptors;
        next.provenance.values.reserve(pending.size());
        for (const auto id : pending) {
            auto node = source.provenance.values[id];
            if (node.op == IR::ScalarValueOp::Phi) {
                for (auto& argument : node.phi_args) argument = map[argument];
            } else {
                const auto arguments = IR::ScalarValueArgCount(node.op);
                for (std::uint32_t i = 0; i < arguments; ++i) node.args[i] = map[node.args[i]];
            }
            next.provenance.values.push_back(std::move(node));
        }
        for (auto& descriptor : next.provenance.descriptors)
            for (std::uint32_t i = 0; i < descriptor.dword_count; ++i)
                descriptor.dwords[i] = map[descriptor.dwords[i]];
        for (auto& read : next.srt.reads) read.value = map[read.value];
        for (auto& id : next.srt.dynamic_reads) id = map[id];


        const auto storage = [](const auto& v) {
            return v.capacity() * sizeof(typename std::decay_t<decltype(v)>::value_type);
        };
        result.bytes_ = sizeof(result) + storage(next.provenance.values) +
            storage(next.provenance.descriptors) + storage(next.srt.reads) +
            storage(next.srt.dynamic_reads) + storage(next.srt.dynamic_sources) +
            storage(next.info.buffers) + storage(next.info.images) +
            storage(next.info.samplers) + storage(next.info.addresses) +
            storage(next.bindings.user_data_registers);
        for (const auto& node : next.provenance.values) result.bytes_ += storage(node.phi_args);
        if (result.bytes_ > MaxBytes) return {};
        return result;
    }
};
}
