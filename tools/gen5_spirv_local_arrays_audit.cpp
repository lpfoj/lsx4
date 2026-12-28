// SPDX-License-Identifier: GPL-2.0-only

#include "executor/ps5_desktop/gen5_spirv_local_arrays.h"
#include <filesystem>
#include <fstream>
#include <iostream>
int main(int argc,char** argv) {
    if(argc!=3)return 2;
    const std::filesystem::path input=argv[1], output=argv[2];
    if (std::filesystem::exists(output)) return 3;
    const auto size=std::filesystem::file_size(input);
    if(size%4 || size<20 || size>1048576)return 4;
    std::vector<std::uint32_t> words(size/4), compact;
    std::ifstream in(input,std::ios::binary);in.read(reinterpret_cast<char*>(words.data()),size);
    if(!in)return 5;
    const auto r=Lsx4::Ps5Desktop::SpirvLocalArrays::Shrink(words,compact);
    std::cout << r.changed << ' ' << r.bytes_before << ' ' << r.bytes_after << ' ' << r.unbounded_arrays;
    for(const auto& a:r.arrays)std::cout << " array:" << a.variable << ':' << a.old_length << "->" << a.new_length;
    std::cout << '\n';
    if(r.changed){std::ofstream out(output,std::ios::binary);
        out.write(reinterpret_cast<const char*>(compact.data()),compact.size()*4);
        if(!out)return 6;}
    return 0;
}
