// SPDX-License-Identifier: GPL-2.0-or-later

#include "executor/ps5_desktop/gen5_compile_artifact_optimization.h"
#include <cassert>
#include <fstream>
#include <iostream>
#include <spirv-tools/libspirv.hpp>

int main(int argc,char**argv) {
    if(argc<2)return 2;
    spvtools::SpirvTools validator(SPV_ENV_VULKAN_1_1);
    for(int i=1;i<argc;++i){
        std::ifstream in(argv[i],std::ios::binary|std::ios::ate);
        const auto size=in.tellg();if(!in||size<24||size>1048576||size%4)return 3;
        std::vector<std::uint32_t> code(static_cast<size_t>(size)/4u);
        in.seekg(0);in.read(reinterpret_cast<char*>(code.data()),size);if(!in)return 4;
        const auto original=code;
        Lsx4::Ps5Desktop::Gen5ComputeCompileRequest request;
        request.stage=Lsx4::Ps5Desktop::Gen5ShaderStage::Compute;
        if(Lsx4::Ps5Desktop::OptimizeGen5CompileArtifact(request,code)||code!=original)return 5;
        request.optimize_spirv=true;
        if(!Lsx4::Ps5Desktop::OptimizeGen5CompileArtifact(request,code)||!validator.Validate(code))return 6;
        auto repeated=original;
        if(!Lsx4::Ps5Desktop::OptimizeGen5CompileArtifact(request,repeated)||repeated!=code)return 7;
        auto invalid=original;invalid[5]=0;const auto saved=invalid;
        if(Lsx4::Ps5Desktop::OptimizeGen5CompileArtifact(request,invalid)||invalid!=saved)return 8;
        std::cout<<"PASS "<<argv[i]<<" words="<<original.size()<<"->"<<code.size()
                 <<" validated exact-cache disabled-original invalid-fallback\n";
    }
}
