// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once
#include <algorithm>
#include <cstdint>
#include <span>
#include <string>
#include <vector>

namespace Lsx4::Ps5Desktop {


template<class Read, class Compile>
bool CompileBoundedShader(const std::uint64_t address,
                          std::span<const std::uint32_t> initial,
                          Read&& read, Compile&& compile, std::string& error) {
    constexpr std::size_t MaxWords = 32768;
    if (initial.empty() || initial.size()>MaxWords || !address) return false;
    std::vector<std::uint32_t> larger;
    auto code=initial;
    for (;;) {
        if (compile(code,error)) {error.clear();return true;}
        if (error!="shader decode reached the code boundary before S_ENDPGM" ||
            code.size()>=MaxWords) return false;
        const auto words=std::min(code.size()*2,MaxWords);
        const auto bytes=words*sizeof(std::uint32_t);
        if (address>UINT64_MAX-bytes) {error="shader read range overflows";return false;}
        larger.resize(words);
        if (!read(address,larger.data(),bytes)) {
            error="shader decode boundary expansion is not fully readable";return false;
        }
        code=larger;
    }
}
}
