#pragma once

#include <cstdint>
#include <map>
#include <set>
#include <string>
#include <vector>

namespace Lsx4::Ps5Desktop {








inline bool NormalizeGen5SharedLoopContinues(
    std::vector<std::uint32_t>& module, std::string& error) {
    const auto fail = [&](const char* message) { error = message; return false; };
    if (module.size() < 5u || module[0] != 0x07230203u || module[3] == 0u) {
        return fail("invalid SPIR-V module header");
    }
    struct Loop { std::size_t offset; std::uint32_t header, latch, fresh, backedge{}; };
    std::vector<Loop> loops;
    std::set<std::uint32_t> selection_merges;
    std::map<std::uint32_t, std::size_t> last_instruction;
    std::map<std::uint32_t, std::vector<std::uint32_t>> successors;
    std::uint32_t block{};
    for (std::size_t at = 5u; at < module.size();) {
        const auto count = module[at] >> 16u, opcode = module[at] & 0xffffu;
        if (count == 0u || count > module.size() - at) return fail("invalid SPIR-V instruction extent");
        if (opcode == 248u) {
            if (count != 2u || module[at + 1u] >= module[3]) return fail("invalid SPIR-V label");
            block = module[at + 1u];
        } else if (opcode == 56u) {
            block = 0u;
        }
        if (block != 0u) last_instruction[block] = at;
        if (opcode == 249u && count == 2u && block != 0u) {
            successors[block] = {module[at + 1u]};
        } else if (opcode == 250u && (count == 4u || count == 6u) && block != 0u) {
            successors[block] = {module[at + 2u], module[at + 3u]};
        }
        if (opcode == 246u) {
            if (count < 4u || block == 0u) return fail("invalid loop declaration");
            loops.push_back({at, block, module[at + 2u], 0u});
        } else if (opcode == 247u) {
            if (count != 3u) return fail("invalid selection declaration");
            selection_merges.insert(module[at + 1u]);
        }
        at += count;
    }
    std::uint32_t bound = module[3];
    std::map<std::size_t, Loop> latches;
    std::map<std::size_t, std::uint32_t> continue_operands;
    std::map<std::uint32_t, Loop> headers;
    for (auto loop : loops) {
        if (!selection_merges.contains(loop.latch)) continue;
        std::set<std::uint32_t> region;
        std::vector<std::uint32_t> pending{loop.latch};
        while (!pending.empty()) {
            const auto label = pending.back(); pending.pop_back();
            if (!region.insert(label).second) continue;
            if (region.size() > 4096u) return fail("shared continue region exceeds bound");
            const auto edges = successors.find(label);
            if (edges == successors.end()) return fail("shared continue region has an exit");
            for (const auto next : edges->second) {
                if (next == loop.header) {
                    if (edges->second.size() != 1u || (loop.backedge && loop.backedge != label))
                        return fail("shared continue has ambiguous back edges");
                    loop.backedge = label;
                } else {
                    pending.push_back(next);
                }
            }
        }
        if (!loop.backedge) return fail("shared continue has no back edge");


        std::map<std::uint32_t, std::size_t> indegree;
        for (const auto label : region) indegree[label] = 0u;
        for (const auto& [from, edges] : successors) for (const auto to : edges) {
            if (!region.contains(to)) continue;
            if (!region.contains(from)) {
                if (to != loop.latch) return fail("external edge enters shared continue region");
            } else {
                ++indegree[to];
            }
        }
        pending.clear();
        for (const auto& [label, degree] : indegree) if (!degree) pending.push_back(label);
        std::size_t visited{};
        while (!pending.empty()) {
            const auto label = pending.back(); pending.pop_back(); ++visited;
            for (const auto to : successors.at(label)) if (region.contains(to) && --indegree[to] == 0u) pending.push_back(to);
        }
        if (visited != region.size()) return fail("shared continue region contains a cycle");
        const auto found = last_instruction.find(loop.backedge);
        if (found == last_instruction.end()) return fail("missing shared loop latch");
        const auto at = found->second;
        if (module[at] != ((2u << 16u) | 249u) || module[at + 1u] != loop.header)
            return fail("shared loop continue is not a direct back edge");
        if (bound == UINT32_MAX) return fail("SPIR-V ID bound overflow");
        loop.fresh = bound++;
        if (!latches.emplace(at, loop).second || !headers.emplace(loop.header, loop).second) {
            return fail("ambiguous shared loop continue");
        }
        continue_operands.emplace(loop.offset + 2u, loop.fresh);
    }
    if (latches.empty()) return true;
    std::vector<std::uint32_t> normalized;
    normalized.reserve(module.size() + latches.size() * 4u);
    normalized.insert(normalized.end(), module.begin(), module.begin() + 5u);
    normalized[3] = bound;
    block = 0u;
    for (std::size_t at = 5u; at < module.size();) {
        const auto count = module[at] >> 16u, opcode = module[at] & 0xffffu;
        if (opcode == 248u) block = module[at + 1u];
        else if (opcode == 56u) block = 0u;
        const auto begin = normalized.size();
        normalized.insert(normalized.end(), module.begin() + at, module.begin() + at + count);
        if (const auto replacement = continue_operands.find(at + 2u);
            opcode == 246u && replacement != continue_operands.end()) {
            normalized[begin + 2u] = replacement->second;
        }
        if (opcode == 245u) {
            if (count < 5u || (count & 1u) == 0u) return fail("invalid SPIR-V phi");
            if (const auto header = headers.find(block); header != headers.end()) {
                for (std::size_t i = 4u; i < count; i += 2u) {
                    if (normalized[begin + i] == header->second.backedge) {
                        normalized[begin + i] = header->second.fresh;
                    }
                }
            }
        }
        if (const auto latch = latches.find(at); latch != latches.end()) {
            normalized[begin + 1u] = latch->second.fresh;
            normalized.insert(normalized.end(), {(2u << 16u) | 248u, latch->second.fresh,
                                                (2u << 16u) | 249u, latch->second.header});
        }
        at += count;
    }
    module.swap(normalized);
    return true;
}

}
