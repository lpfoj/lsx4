// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <set>
#include "manual_interpolation_geometry.h"

namespace Shader::Backend::SPIRV {
namespace ManualInterpolationDetail {
// An equivalent diagnostic interface: three independent Flat variables instead
// of one Flat array. No arithmetic, resources, locations or vertex order change.
// Only direct constant-index consumers are accepted; failure is non-mutating.
inline bool SplitFlatArrays(std::span<const std::uint32_t> code, std::uint32_t stage,
                            std::uint32_t storage, Words& result) {
    Module module;
    if (!module.Parse(code, stage)) return false;
    struct Split {
        std::uint32_t type, pointer;
        std::array<std::uint32_t,3> vars;
    };
    std::map<std::uint32_t,Split> splits;
    auto next = code[3];
    for (const auto var : module.variables) {
        const auto& n = module.Get(var);
        const auto& t = module.Get(module.Pointee(n));
        if (n.storage != storage || !n.flat || n.location == UINT32_MAX || t.op != 28)
            continue;
        if (module.Get(t.size).op != 43 || module.Get(t.size).size != 3 ||
            !module.FloatComponents(t.element) || n.special || n.no_perspective || n.per_vertex)
            return false;
        std::uint32_t pointer=0;
        // CopyObject requires the exact pointer type ID, not a duplicate type
        // declaration with the same pointee/storage class.
        for (const auto& instruction:module.instructions) {
            const auto op=instruction[0]&0xffff;
            if ((op==65 || op==66) && instruction.size()==5 && instruction[3]==var) {
                if (pointer && pointer!=instruction[1]) return false;
                pointer=instruction[1];
            }
        }
        if (pointer && (module.Get(pointer).op!=32 ||
                        module.Get(pointer).storage!=storage ||
                        module.Get(pointer).element!=t.element)) return false;
        for (const auto& [id,node]:module.nodes)
            if (!pointer && node.op==32 && node.storage==storage && node.element==t.element) {
                pointer=id;
                break;
            }
        const bool new_pointer=pointer==0;
        if (new_pointer) pointer=next++;
        splits.emplace(var, Split{t.element,pointer,{next++,next++,next++}});
    }
    if (splits.empty()) return false;
    Words out(code.begin(),code.begin()+5);
    bool function = false;
    std::set<std::uint32_t> defined_pointers;
    for (auto w : module.instructions) {
        const auto op = w[0]&0xffff;
        if (op==32 && !defined_pointers.insert(w[1]).second) continue;
        if (op == 54) function = true;
        if (op == 15) {
            // Find the end of the nul-terminated entry-point name, not a fixed
            // five-word assumption. Expand only the interface ID list.
            std::size_t first = 3;
            bool ended = false;
            for (;first<w.size() && !ended;++first)
                for (unsigned shift=0;shift<32;shift+=8)
                    ended |= ((w[first]>>shift)&255)==0;
            if (!ended) return false;
            Words entry(w.begin(),w.begin()+first);
            for (auto at=first;at<w.size();++at) {
                const auto it=splits.find(w[at]);
                if (it==splits.end()) entry.push_back(w[at]);
                else entry.insert(entry.end(),it->second.vars.begin(),it->second.vars.end());
            }
            entry[0]=(std::uint32_t(entry.size())<<16)|op;
            out.insert(out.end(),entry.begin(),entry.end());
            continue;
        }
        if (op==5 && w.size()>1 && splits.contains(w[1])) continue; // OpName.
        if (op==71 && w.size()>2 && splits.contains(w[1])) {
            if (!((w[2]==14 && w.size()==3) || (w[2]==30 && w.size()==4))) return false;
            const auto& split=splits.at(w[1]);
            for (unsigned k=0;k<3;++k) {
                auto annotation=w;
                annotation[1]=split.vars[k];
                if (w[2]==30) annotation[3]+=k;
                out.insert(out.end(),annotation.begin(),annotation.end());
            }
            continue;
        }
        if (op==59 && w.size()==4 && splits.contains(w[2])) {
            const auto& split=splits.at(w[2]);
            if (defined_pointers.insert(split.pointer).second)
                Emit(out,32,{split.pointer,storage,split.type});
            for (const auto var:split.vars) Emit(out,59,{split.pointer,var,storage});
            continue;
        }
        if ((op==65 || op==66) && w.size()>=5 && splits.contains(w[3])) {
            const auto& index=module.Get(w[4]);
            if (index.op!=43 || index.size>=3) return false;
            const auto var=splits.at(w[3]).vars[index.size];
            if (w.size()==5) Emit(out,83,{w[1],w[2],var}); // Pointer OpCopyObject.
            else {
                w[3]=var;
                w.erase(w.begin()+4);
                w[0]=(std::uint32_t(w.size())<<16)|op;
                out.insert(out.end(),w.begin(),w.end());
            }
            continue;
        }
        if (function) {
            // A conservative def-use guard. Ignore only known literal operands;
            // reject whole-array loads, pointer escapes and unknown consumers.
            for (std::size_t at=1;at<w.size();++at) {
                if ((op==12 && at==4) || // ExtInst instruction number.
                    (op==79 && at>=5) || // VectorShuffle components.
                    (op==81 && at>=4) || // CompositeExtract indices.
                    (op==82 && at>=5))   // CompositeInsert indices.
                    continue;
                if (splits.contains(w[at])) return false;
            }
        } else if (op==71 && w.size()>1 && splits.contains(w[1])) return false;
        out.insert(out.end(),w.begin(),w.end());
    }
    out[3]=next;
    result=std::move(out);
    return true;
}
} // namespace ManualInterpolationDetail

inline bool SplitManualInterpolationInterface(ManualInterpolationGeometry& pair) {
    std::vector<std::uint32_t> geometry,pixel;
    if (!ManualInterpolationDetail::SplitFlatArrays(pair.geometry,3,3,geometry) ||
        !ManualInterpolationDetail::SplitFlatArrays(pair.pixel,4,1,pixel)) return false;
    pair.geometry=std::move(geometry);
    pair.pixel=std::move(pixel);
    return true;
}
} // namespace Shader::Backend::SPIRV
