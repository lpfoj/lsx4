#pragma once

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <vector>

namespace Lsx4::Ps5Desktop {





template <typename Program>
std::size_t PreserveGen5ParallelBufferLoads(Program& program) {
    using Instruction = typename decltype(program.blocks[0].instructions)::value_type;
    using Opcode = decltype(Instruction{}.op);
    using Kind = decltype(Instruction{}.dst.kind);
    using File = decltype(Instruction{}.dst.reg.file);


    std::uint32_t scratch = 256;
    for (const auto& block : program.blocks) {
        for (const auto& inst : block.instructions) {
            const auto admit = [&](const auto& operand) {
                if (operand.kind == Kind::Register && operand.reg.file == File::Vector) {
                    if (operand.reg.index > 4096u) return false;
                    scratch = std::max(scratch, operand.reg.index + 16u);
                }
                return true;
            };
            if (!admit(inst.dst) || !admit(inst.dst2) || inst.src_count > 4u) return 0;
            for (std::uint32_t s=0; s<inst.src_count; ++s)
                if (!admit(inst.src[s])) return 0;
        }
    }
    std::size_t changed = 0;
    for (auto& block : program.blocks) {
        std::vector<Instruction> out;
        out.reserve(block.instructions.size());
        for (std::size_t begin=0; begin<block.instructions.size();) {
            std::size_t end=begin+1;
            const auto& first=block.instructions[begin];
            while (end<block.instructions.size() && block.instructions[end].pc==first.pc) ++end;
            const auto count=end-begin;
            bool eligible=count>=2 && count<=4 && first.op==Opcode::BufferLoadDword;
            bool overlap=false;
            for (std::size_t i=begin; eligible && i<end; ++i) {
                const auto& inst=block.instructions[i];
                eligible=inst.op==Opcode::BufferLoadDword && inst.src_count==first.src_count &&
                    inst.dst.kind==Kind::Register && inst.dst.reg.file==File::Vector &&
                    inst.dst2.kind==Kind::Null && inst.memory.data_bits==32u &&
                    inst.memory.component_count==count && inst.memory.component_index==i-begin;
                for (std::uint32_t s=0; eligible && s<inst.src_count; ++s)
                    eligible=inst.src[s]==first.src[s];
                for (std::size_t j=begin; eligible && j<i; ++j) {
                    eligible=!(inst.dst.reg==block.instructions[j].dst.reg);
                    for (std::uint32_t s=0; s<inst.src_count; ++s)
                        overlap |= inst.src[s].kind==Kind::Register &&
                            inst.src[s].reg==block.instructions[j].dst.reg;
                }
            }
            if (eligible && overlap) {
                for (std::size_t i=begin; i<end; ++i) {
                    auto load=block.instructions[i];
                    load.dst={}; load.dst.kind=Kind::Register;
                    load.dst.reg={File::Vector,scratch+static_cast<std::uint32_t>(i-begin)};
                    out.push_back(load);
                }
                for (std::size_t i=begin; i<end; ++i) {
                    Instruction move{};
                    move.pc=first.pc; move.op=Opcode::MoveU32;
                    move.dst=block.instructions[i].dst; move.src_count=1;
                    move.src[0].kind=Kind::Register;
                    move.src[0].reg={File::Vector,scratch+static_cast<std::uint32_t>(i-begin)};
                    out.push_back(move);
                }
                ++changed;
            } else {
                out.insert(out.end(),block.instructions.begin()+begin,block.instructions.begin()+end);
            }
            begin=end;
        }
        block.instructions.swap(out);
    }
    return changed;
}

}
