// SPDX-License-Identifier: GPL-2.0-or-later

#include "executor/ps5_desktop/gen5_spirv_optimizer.h"
#include <fstream>
#include <iostream>

int main(int argc,char** argv) {
    if(argc!=2)return 2;
    std::ifstream input(argv[1],std::ios::binary|std::ios::ate);
    const auto bytes=input.tellg();
    if(!input || bytes<24 || bytes>1048576 || bytes%4)return 3;
    std::vector<std::uint32_t> original(static_cast<std::size_t>(bytes)/4u);
    input.seekg(0);input.read(reinterpret_cast<char*>(original.data()),bytes);
    if(!input)return 4;
    const auto saved=original;
    std::vector<std::uint32_t> first,second;
    std::string error="stale";
    if(!Lsx4::Ps5Desktop::OptimizeGen5SpirvCandidate(original,first,error)) {
        std::cerr<<error<<'\n';return 5;
    }
    if(!error.empty() || original!=saved || first.empty())return 6;
    error="stale";
    if(!Lsx4::Ps5Desktop::OptimizeGen5SpirvCandidate(original,second,error) ||
       !error.empty() || first!=second || original!=saved)return 7;
    auto invalid=original;invalid[0]=0;
    const auto invalid_saved=invalid;
    if(Lsx4::Ps5Desktop::OptimizeGen5SpirvCandidate(invalid,second,error) ||
       !second.empty() || error.empty() || invalid!=invalid_saved)return 8;
    invalid=original;invalid[5]=0;
    if(Lsx4::Ps5Desktop::OptimizeGen5SpirvCandidate(invalid,second,error) ||
       !second.empty() || error.empty())return 9;
    std::cout<<"PASS original_words="<<original.size()<<" optimized_words="<<first.size()
             <<" exact_cache=1 invalid_fallback=1 input_immutable=1\n";
}
