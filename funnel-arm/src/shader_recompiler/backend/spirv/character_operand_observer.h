// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include "manual_interpolation_geometry.h"

namespace Shader::Backend::SPIRV {
inline constexpr std::uint32_t CharacterOperandBaseWords = 65536;
inline constexpr std::uint32_t CharacterOperandStrideWords = 128;
inline constexpr std::uint32_t CharacterOperandVertices = 1077;
inline constexpr std::uint32_t CharacterOperandCaptureBytes =
    (CharacterOperandBaseWords + CharacterOperandStrideWords * CharacterOperandVertices) * 4;

// One exact retained diagnostic module only. This is not a translation fix or
// a replacement resource fetch: record existing SSA values as they are consumed.
// Caller must require the explicit title marker, vertex stores capability and
// private set 1/binding 0. Duplicate indexed invocations use atomic stores.
inline bool ObserveCharacterOperands(std::span<const std::uint32_t> source,
    std::vector<std::uint32_t>& output,
    std::vector<std::pair<std::uint32_t, std::uint32_t>>* mapping = nullptr) {
    using namespace ManualInterpolationDetail;
    output.clear();
    if (mapping) mapping->clear();
    if (source.size() != 8042) return false;
    std::uint64_t hash = 14695981039346656037ULL;
    for (auto word : source) for (unsigned shift = 0; shift != 32; shift += 8)
        hash = (hash ^ ((word >> shift) & 255)) * 1099511628211ULL;
    if (hash != 0x802b77ff861cb0afULL) return false;
    Module module;
    if (!module.Parse(source, 0)) return false;
    std::map<std::string, std::uint32_t> names;
    std::map<std::uint32_t, std::uint32_t> constants, access_base, access_index;
    std::uint32_t vertex_var{}, position_var{};
    for (const auto& w : module.instructions) {
        const auto op = w[0] & 65535;
        if (op == 5) names[std::string(reinterpret_cast<const char*>(w.data()+2))] = w[1];
        if (op == 43 && w.size() == 4) constants[w[2]] = w[3];
        if (op == 71 && w.size() == 4 && w[2] == 11) {
            if (w[3] == 42) vertex_var = w[1];
            if (w[3] == 0) position_var = w[1];
        }
        if (op == 65) { access_base[w[2]] = w[3]; access_index[w[2]] = w.back(); }
    }
    const auto u32 = names.at("u32_id"), f32 = names.at("f32_id");
    const auto void_type = names.at("void_id"), bool_type = names.at("bool_id");
    if (!vertex_var || !position_var) return false;
    std::map<std::uint32_t, std::uint32_t> slots{
        {167,0},{172,1},{190,2},{193,3},{196,4},{209,5},{212,6},
        {1043,7},{1044,8},{1045,9}};
    for (unsigned i = 0; i < 8; ++i) slots[names.at("buf"+std::to_string(i+4)+"_off")] = 14+i;
    for (unsigned i = 0; i < 4; ++i) slots[names.at("ud_"+std::to_string(i+2))] = 22+i;
    unsigned bone_count = 0, flat_count = 0, position_count = 0;
    for (const auto& w : module.instructions) {
        const auto op = w[0] & 65535;
        if (op == 61 && access_base.contains(w[3])) {
            const auto base = access_base.at(w[3]);
            if (base == names.at("ssbo_10")) slots[w[2]] = 26 + bone_count++;
            if (base == names.at("srt_flatbuf")) slots[w[2]] = 74 + flat_count++;
        }
        if (op == 62 && access_base.contains(w[1]) && access_base.at(w[1]) == position_var) {
            const auto component = constants.at(access_index.at(w[1]));
            if (component >= 4) return false;
            slots[w[2]] = 10 + component;
            ++position_count;
        }
    }
    if (bone_count != 48 || flat_count != 32 || position_count != 4) return false;
    std::uint32_t next = source[3];
    const auto id = [&] { return next++; };
    const auto array=id(), block=id(), block_ptr=id(), word_ptr=id(), variable=id();
    const auto function_type=id(), function=id();
    Words decorations, globals, helper;
    Emit(decorations,71,{array,6,4}); Emit(decorations,71,{block,2});
    Emit(decorations,72,{block,0,35,0});
    Emit(decorations,71,{variable,34,1}); Emit(decorations,71,{variable,33,0});
    Emit(globals,29,{array,u32}); Emit(globals,30,{block,array});
    Emit(globals,32,{block_ptr,12,block}); Emit(globals,32,{word_ptr,12,u32});
    Emit(globals,59,{block_ptr,variable,12});
    Emit(globals,33,{function_type,void_type,u32,u32});
    std::map<std::uint32_t,std::uint32_t> literals;
    const auto constant = [&](std::uint32_t value) {
        if (literals.contains(value)) return literals.at(value);
        const auto result=id(); literals[value]=result; Emit(globals,43,{u32,result,value});return result;
    };
    const auto zero=constant(0), one=constant(1), base=constant(CharacterOperandBaseWords);
    const auto stride=constant(CharacterOperandStrideWords), vertices=constant(CharacterOperandVertices);
    const auto words=constant(CharacterOperandCaptureBytes/4);
    for (auto [value, slot] : slots) constant(slot);
    const auto slot_param=id(), value_param=id(), entry=id(), length=id(), vertex=id();
    const auto enough=id(), in_range=id(), permitted=id(), write=id(), done=id();
    const auto record=id(), offset=id(), address=id(), pointer=id(), previous=id();
    Emit(helper,54,{void_type,function,0,function_type});
    Emit(helper,55,{u32,slot_param}); Emit(helper,55,{u32,value_param}); Emit(helper,248,{entry});
    Emit(helper,68,{u32,length,variable,0}); Emit(helper,61,{u32,vertex,vertex_var});
    Emit(helper,174,{bool_type,enough,length,words}); // unsigned >=
    Emit(helper,176,{bool_type,in_range,vertex,vertices});
    Emit(helper,167,{bool_type,permitted,enough,in_range});
    Emit(helper,247,{done,0}); Emit(helper,250,{permitted,write,done}); Emit(helper,248,{write});
    Emit(helper,132,{u32,record,vertex,stride}); Emit(helper,128,{u32,offset,record,base});
    Emit(helper,128,{u32,address,offset,slot_param});
    Emit(helper,65,{word_ptr,pointer,variable,zero,address});
    Emit(helper,229,{u32,previous,pointer,one,zero,value_param});
    Emit(helper,249,{done}); Emit(helper,248,{done}); Emit(helper,253,{}); Emit(helper,56,{});
    output.assign(source.begin(), source.begin()+5);
    bool decorated=false, declared=false, body=false;
    Words pending_phi;
    std::size_t recorded=0;
    for (const auto& original : module.instructions) {
        Words w=original; const auto op=w[0]&65535;
        if (!decorated && op>=19 && op<=39) {
            output.insert(output.end(),decorations.begin(),decorations.end()); decorated=true;
        }
        if (!declared && op==54) {
            output.insert(output.end(),globals.begin(),globals.end()); declared=true;body=true;
        }
        if (op==15) {w.push_back(variable);w[0]+=1u<<16;}
        if (op!=245 && !pending_phi.empty()) {
            output.insert(output.end(),pending_phi.begin(),pending_phi.end());pending_phi.clear();
        }
        output.insert(output.end(),w.begin(),w.end());
        if (!body || w.size()<3 || (w[1]!=u32 && w[1]!=f32) || !slots.contains(w[2])) continue;
        // Exact source fingerprint makes these result IDs unambiguous. Only
        // typed u32/f32 results are admitted; never reinterpret another opcode.
        if (w[1]!=u32 && w[1]!=f32) return false;
        Words stores; auto value=w[2];
        if (w[1]==f32) {const auto bits=id();Emit(stores,124,{u32,bits,value});value=bits;}
        Emit(stores,57,{void_type,id(),function,constant(slots.at(w[2])),value});
        auto& destination=op==245?pending_phi:output;
        destination.insert(destination.end(),stores.begin(),stores.end());
        if (mapping) mapping->emplace_back(slots.at(w[2]),w[2]);
        ++recorded;
    }
    if (recorded!=slots.size() || !pending_phi.empty()) {output.clear();return false;}
    output.insert(output.end(),helper.begin(),helper.end());output[3]=next;
    return true;
}
} // namespace Shader::Backend::SPIRV
