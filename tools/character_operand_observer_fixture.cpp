
#include "../funnel-arm/src/shader_recompiler/backend/spirv/character_operand_observer.h"
#include <cassert>
#include <fstream>
#include <iostream>
int main(int argc, char** argv) {
    assert(argc==3);
    std::ifstream input(argv[1],std::ios::binary|std::ios::ate);assert(input);
    auto size=input.tellg();assert(size>0 && size%4==0);input.seekg(0);
    std::vector<std::uint32_t> source(size/4), observed;
    input.read(reinterpret_cast<char*>(source.data()),size);assert(input);
    std::vector<std::pair<std::uint32_t,std::uint32_t>> mapping;
    assert(Shader::Backend::SPIRV::ObserveCharacterOperands(source,observed,&mapping));
    std::ofstream output(argv[2],std::ios::binary);
    output.write(reinterpret_cast<char*>(observed.data()),observed.size()*4);assert(output);
    for(auto [slot,id]:mapping)std::cout<<slot<<" "<<id<<"\n";
    source.back()^=1;assert(!Shader::Backend::SPIRV::ObserveCharacterOperands(source,observed));
    assert(observed.empty());
    source.resize(3);assert(!Shader::Backend::SPIRV::ObserveCharacterOperands(source,observed));
}
