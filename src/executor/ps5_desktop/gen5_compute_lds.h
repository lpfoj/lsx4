// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <algorithm>
#include <cstdint>
#include <span>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace Lsx4::Ps5Desktop {


inline std::uint32_t Gen5DeclaredComputeLdsDwords(std::uint32_t rsrc2) {
    return ((rsrc2 >> 15u) & 0x1ffu) * 128u;
}




inline bool ConfigureGen5ComputeLds(std::vector<std::uint32_t>& code,
    std::uint32_t declared_dwords, std::uint32_t& allocated_bytes, std::string& error) {
    allocated_bytes = 0u;
    const auto fail = [&](const char* message) { error=message; return false; };
    if (code.size()<5u || code.size()>1048576u || code[0]!=0x07230203u ||
        code[3]==0u || code[3]>1048576u || declared_dwords>16384u)
        return fail("invalid compute LDS reservation/module");
    std::vector<std::size_t> instructions;
    std::unordered_map<std::uint32_t,std::size_t> ints, constants, arrays, pointers;
    std::size_t variable=0u, function_start=code.size();
    for (std::size_t p=5;p<code.size();) {
        const auto wc=code[p]>>16u, op=code[p]&0xffffu;
        if (!wc || wc>code.size()-p) return fail("malformed compute LDS module");
        instructions.push_back(p);
        if (op==21u && wc==4u) ints[code[p+1]]=p;
        if (op==43u && wc==4u) constants[code[p+2]]=p;
        if (op==28u && wc==4u) arrays[code[p+1]]=p;
        if (op==32u && wc==4u) pointers[code[p+1]]=p;
        if (op==54u) function_start=std::min(function_start,p);
        if (op==59u && wc>=4u && code[p+3]==4u) {
            if (variable || wc!=4u || p>=function_start)
                return fail("unsupported compute LDS variable shape");
            variable=p;
        }
        p+=wc;
    }
    if (!variable) {
        if (declared_dwords) return fail("declared compute LDS has no workgroup backing");
        return true;
    }
    auto pointer=pointers.find(code[variable+1]);
    if (pointer==pointers.end() || code[pointer->second+2]!=4u)
        return fail("invalid compute LDS pointer");
    auto array=arrays.find(code[pointer->second+3]);
    if (array==arrays.end()) return fail("unsupported compute LDS array");
    const auto element_id=code[array->second+2];
    const auto integer=ints.find(element_id);
    const auto length=constants.find(code[array->second+3]);
    if (integer==ints.end() || code[integer->second+2]!=32u || code[integer->second+3]!=0u ||
        length==constants.end() || code[length->second+1]!=element_id)
        return fail("unsupported compute LDS element/length");
    const auto original_dwords=code[length->second+3];
    if (!original_dwords || original_dwords>16384u)
        return fail("invalid emitted compute LDS capacity");
    const auto desired=std::max(original_dwords,declared_dwords);
    if (desired==original_dwords) { allocated_bytes=desired*4u; return true; }

    const auto variable_id=code[variable+2];
    std::unordered_set<std::uint32_t> indices;
    for (auto p:instructions) {
        const auto wc=code[p]>>16u, op=code[p]&0xffffu;
        if (op==65u && wc>=5u && code[p+3]==variable_id) {
            if (wc!=5u) return fail("unsupported compute LDS access chain");
            indices.insert(code[p+4]);
        } else if (p>=function_start) {

            for (std::size_t i=1;i<wc;++i)
                if (code[p+i]==variable_id) return fail("unsupported compute LDS backing use");
        }
    }
    std::vector<std::size_t> bounds;
    for (auto p:instructions) {
        if ((code[p]&0xffffu)!=176u || (code[p]>>16u)!=5u ||
            !indices.contains(code[p+3])) continue;
        const auto bound=constants.find(code[p+4]);
        if (bound==constants.end() || code[bound->second+1]!=element_id ||
            code[bound->second+3]!=original_dwords) continue;
        const auto index=code[p+3];
        const auto constant_index=constants.find(index);
        if (constant_index!=constants.end()) {
            if (code[constant_index->second+3]<original_dwords) continue;
            return fail("ambiguous constant compute LDS bound");
        }


        for (auto use:instructions) {
            if (use<function_start) continue;
            const auto wc=code[use]>>16u, op=code[use]&0xffffu;
            if (wc>=3u && code[use+2]==index) continue;
            if (use==p || (op==65u && wc==5u && code[use+3]==variable_id)) continue;
            for (std::size_t i=1;i<wc;++i)
                if (code[use+i]==index) return fail("ambiguous compute LDS bound index");
        }
        bounds.push_back(p+4u);
    }
    if (code[3]>1048573u) return fail("compute LDS module ID budget exceeded");
    const auto constant_id=code[3], array_id=constant_id+1u, pointer_id=constant_id+2u;
    auto updated=code;
    updated[variable+1]=pointer_id;
    for (const auto bound:bounds) updated[bound]=constant_id;
    const std::uint32_t declarations[]={
        (4u<<16u)|43u,element_id,constant_id,desired,
        (4u<<16u)|28u,array_id,element_id,constant_id,
        (4u<<16u)|32u,pointer_id,4u,array_id};
    updated.insert(updated.begin()+array->second,std::begin(declarations),std::end(declarations));
    updated[3]+=3u;
    code=std::move(updated);
    allocated_bytes=desired*4u;
    return true;
}

inline bool Gen5ComputeLdsFitsDevice(std::uint32_t bytes, std::uint32_t device_limit) {
    return bytes<=65536u && bytes<=device_limit;
}
}
