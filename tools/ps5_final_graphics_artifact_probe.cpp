// SPDX-License-Identifier: GPL-2.0-or-later

#include "executor/ps5_desktop/gen5_compile_artifact_optimization.h"
#include "executor/ps5_desktop/gen5_async_graphics_artifacts.h"
#include "executor/ps5_desktop/gen5_fragment_link.h"
#include "executor/ps5_desktop/gen5_rect_list.h"
#include <fstream>
#include <iostream>
#include <chrono>
#include <spirv-tools/libspirv.hpp>
using namespace Lsx4::Ps5Desktop;

int main(int argc,char**argv){
    Gen5AsyncGraphicsArtifacts async;
    spvtools::SpirvTools validator(SPV_ENV_VULKAN_1_1);
    const char* fragment=R"(
OpCapability Shader
OpMemoryModel Logical GLSL450
OpEntryPoint Fragment %main "main" %input %output
OpExecutionMode %main OriginUpperLeft
OpDecorate %input Location 0
OpDecorate %output Location 0
%void = OpTypeVoid
%fn = OpTypeFunction %void
%float = OpTypeFloat 32
%vec = OpTypeVector %float 4
%pin = OpTypePointer Input %vec
%pout = OpTypePointer Output %vec
%zero = OpConstant %float 0
%color = OpConstantComposite %vec %zero %zero %zero %zero
%input = OpVariable %pin Input
%output = OpVariable %pout Output
%main = OpFunction %void None %fn
%entry = OpLabel
OpStore %output %color
OpReturn
OpFunctionEnd
)";
    std::vector<uint32_t> original,early,linked,owned;std::string error;bool applied=false;
    if(!validator.Assemble(fragment,&original)||!validator.Validate(original))return 2;
    if(!ZeroGen5UnwrittenFragmentInputs(original,1,linked)||!validator.Validate(linked))return 3;
    if(!OptimizeGen5SpirvCandidate(original,early,error))return 4;
    std::vector<uint32_t> refused;
    if(ZeroGen5UnwrittenFragmentInputs(early,1,refused))return 5;
    auto selected=SelectGen5FinalGraphicsArtifact(true,linked,owned,applied);
    if(!applied||!validator.Validate(selected.data(),selected.size()))return 6;
    std::cout<<"PASS exact BA fragment-link failure reproduced; link-before-opt valid\n";
    for(int i=1;i<argc;++i){
        std::ifstream in(argv[i],std::ios::binary|std::ios::ate);const auto bytes=in.tellg();
        if(!in||bytes<24||bytes>1048576||bytes%4)return 7;
        std::vector<uint32_t> code(static_cast<size_t>(bytes)/4u);in.seekg(0);
        in.read(reinterpret_cast<char*>(code.data()),bytes);if(!in)return 8;
        const auto saved=code;
        if(std::string(argv[i]).find("928e6cd00")!=std::string::npos){
            if(!LowerGen5PositionRect(code,linked)||!validator.Validate(linked))return 9;
            code=linked;
        }
        const auto module_before=code;
        selected=SelectGen5FinalGraphicsArtifact(false,code,owned,applied);
        if(applied||selected.data()!=code.data()||!owned.empty())return 10;
        selected=SelectGen5FinalGraphicsArtifact(true,code,owned,applied);
        if(!applied||!validator.Validate(selected.data(),selected.size())||code!=module_before)return 11;
        const auto final=owned;std::vector<uint32_t>again;
        selected=SelectGen5FinalGraphicsArtifact(true,code,again,applied);
        if(!applied||again!=final)return 12;



        Gen5AsyncGraphicsArtifacts::Pin pin;
        const auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(20);
        do {
            pin=async.FindOrQueue(code);
            if(std::chrono::steady_clock::now()>deadline)return 14;
            if(!pin)std::this_thread::yield();
        }while(!pin);
        if(pin->optimized!=final||pin->original!=module_before)return 15;
        code[5]=0;const auto invalid=code;
        selected=SelectGen5FinalGraphicsArtifact(true,code,owned,applied);
        if(applied||selected.data()!=code.data()||!owned.empty()||code!=invalid)return 13;
        std::cout<<"PASS "<<argv[i]<<" final-words="<<module_before.size()<<"->"<<final.size()
                 <<" validated post-lowering immutable-source exact-cache invalid-fallback\n";
    }
}
