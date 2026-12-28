"""Differential execution against the real scalar evaluator and materializer."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from test_ps4_shader_mbcnt_execution import compiler_command
from tests.test_exact_snapshot_retry_execution import block

ROOT = Path(__file__).resolve().parents[1]
DEP = ROOT / 'third_party/gen5_shader_translator'


class ResourceScalarPlan(unittest.TestCase):
    def test_real_materializer_fresh_reads_phis_failures_and_scalar_operations(self):
        compiler, env, msvc = compiler_command()
        includes = [ROOT/'src', ROOT/'src/executor/ps5_desktop/translator_compat',
                    ROOT/'build/android-arm64-ps5both/generated/gen5_translator', DEP/'src',
                    ROOT/'externals/fmt/include']
        sources = [DEP/'src/graphics/shader/recompiler'/name for name in
                   ('ScalarProvenance.cpp', 'SrtWalker.cpp', 'ResourceMaterialization.cpp')]
        sources.append(DEP/'src/graphics/guest_gpu/gpu_format.cpp')
        program = r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define LSX4_PS5_COMPACT_RESOURCE_PLAN 1
#include "executor/ps5_desktop/gen5_resource_scalar_plan.h"
#include "executor/ps5_desktop/gen5_shader_reuse_key.h"
#include "executor/ps5_desktop/gen5_pinned_cache_budget.h"
#include "graphics/shader/recompiler/ShaderRecompiler.h"
#include "graphics/shader/recompiler/ResourceMaterialization.h"
#include "graphics/shader/shaderBindings.h"
#include <cassert>
#include <map>
#include <string>
#include <cstdio>
#include <list>
#include <mutex>
#include <unordered_map>
#ifdef _WIN32
#include <stdlib.h>
#endif
using namespace Libs::Graphics::ShaderRecompiler;
using namespace Libs::Graphics::ShaderRecompiler::IR;
using namespace Lsx4::Ps5Desktop;
struct Memory {
 std::map<uint64_t,uint32_t> words;
 std::vector<uint64_t> reads;
 bool allowed=true;
 static bool Read(void* p,uint64_t address,uint32_t* out){
  auto& m=*static_cast<Memory*>(p);m.reads.push_back(address);
  if(!m.allowed || !m.words.contains(address)) return false;
  *out=m.words.at(address);return true;
 }
};
Program Base(){
 Program p;p.stage=Libs::Graphics::ShaderType::Vertex;p.shader_hash=0x123456;p.user_data_base=8;
 p.srt_plan_complete=true;p.resource_tracking_complete=true;p.binding_layout_complete=true;
 p.bindings.user_data_registers={8,9,10,11,12,13};
 p.provenance.values.resize(4096);
 p.provenance.values[0].op=ScalarValueOp::Undefined;
 p.provenance.values[1].op=ScalarValueOp::Unknown;
 for(unsigned i=2;i<4096;++i){p.provenance.values[i].op=ScalarValueOp::Constant;p.provenance.values[i].imm=i;}
 // Deliberately far-apart IDs, including a forward reference and shared SRT read.
 for(unsigned i=0;i<6;++i){p.provenance.values[3000+i].op=ScalarValueOp::UserData;p.provenance.values[3000+i].imm=8+i;}
 auto& read=p.provenance.values[3500];read.op=ScalarValueOp::ReadConst;read.imm=0;read.args={3000,3001,3002};
 auto& phi=p.provenance.values[3700];phi.op=ScalarValueOp::Phi;phi.phi_args={3500,3500};
 DescriptorValue d;d.dword_count=4;d.dwords={3700,3003,3004,3005};p.provenance.descriptors={d};
 p.info.buffers.push_back({.source=2,.first_use_pc=0x40});
 p.srt.reads.push_back({.value=3500,.flat_offset=0,.use_pc=0x80});
 p.srt.dynamic_reads={3500}; // ID renumbered even though not flattened here.
 return p;
}
bool Equal(const ResourceSnapshot& a,const ResourceSnapshot& b){
 return a.buffers==b.buffers && a.images==b.images && a.samplers==b.samplers &&
  a.addresses==b.addresses && a.flattened_srt==b.flattened_srt && a.user_data==b.user_data;
}
void Differential(const Program& p,std::array<uint32_t,6> ud,Memory memory,int expected=-1){
 auto plan=Gen5ResourceScalarPlan::Build(p);assert(plan);
 assert(plan->Bytes()<=Gen5ResourceScalarPlan::MaxBytes);
 assert(plan->ProgramView().provenance.values.size()<30);
 assert(plan->ProgramView().blocks.empty());
 assert(p.provenance.values.size()==4096 && p.provenance.descriptors[0].dwords[0]==3700);
 auto other=memory;
 SrtRuntime a{.user_data=ud,.shader_base=0x123456,.read_memory=Memory::Read,.userdata=&memory};
 auto b=a;b.userdata=&other;
 ResourceSnapshot left,right;left.user_data={0xdead};right.user_data={0xdead};
 const auto before=left;
 std::string x,y;
 auto ok=MaterializeResources(p,a,left,&x);
 auto compact_ok=MaterializeResources(plan->ProgramView(),b,right,&y);
 if(expected>=0){if(ok!=bool(expected))std::fprintf(stderr,"materializer expected=%d actual=%u error=%s\n",expected,unsigned(ok),x.c_str());assert(ok==bool(expected));}
 assert(ok==compact_ok && Equal(left,right) && memory.reads==other.reads);
 if(!ok){assert(Equal(left,before));assert(!x.empty()&&!y.empty());}
 else assert(ValidateResourceSpecialization(p,left,nullptr)==ValidateResourceSpecialization(p,right,nullptr));
}
int main(){
#ifdef _WIN32
 _set_error_mode(_OUT_TO_STDERR);
#endif
 auto p=Base();Memory m;m.words[0x1000]=0x3000;m.words[0x2000]=0x4000;
 std::array<uint32_t,6>ud{0x1000,0,0,0x00100000,64,0};
 for(unsigned i=0;i<500;++i){ud[0]=(i&1)?0x1000:0x2000;ud[4]=i+1;m.words[ud[0]]=0x5000+i;
  Differential(p,ud,m,1);}
 m.allowed=false;Differential(p,ud,m,0);m.allowed=true;
 ud[0]=0x9000;Differential(p,ud,m,0);ud[0]=0x1000;
 // Unknown, cyclic and unequal phi failures remain failures. No invented scalar.
 p.provenance.values[3700].phi_args={3700,1};Differential(p,ud,m,0);
 p.provenance.values[3700].phi_args={3700,3003,3004};Differential(p,ud,m);
 p.provenance.values[3700].phi_args={3701};
 p.provenance.values[3701].op=ScalarValueOp::Phi;p.provenance.values[3701].phi_args={3700};Differential(p,ud,m);
 p=Base();p.srt.dynamic_sources={2};Differential(p,ud,m);
 // Every existing arithmetic/read/PC-relative operation uses the SAME evaluator.
 for(unsigned op=unsigned(ScalarValueOp::Undefined);op<=unsigned(ScalarValueOp::Phi);++op){
  p=Base();auto& node=p.provenance.values[3700];node.op=ScalarValueOp(op);node.imm=12;
  node.args={3000,3001,3002,3003,3004};node.phi_args={3003,3003};
  Differential(p,ud,m);
 }
 // Admission refusals do not mutate the original or make an executable plan.
 p=Base();p.provenance.descriptors[0].dwords[1]=65536;assert(!Gen5ResourceScalarPlan::Build(p));
 p=Base();p.srt.reads[0].value=65536;assert(!Gen5ResourceScalarPlan::Build(p));
 p=Base();p.provenance.values[3500].args[0]=65536;assert(!Gen5ResourceScalarPlan::Build(p));
 p=Base();p.provenance.descriptors[0].dword_count=9;assert(!Gen5ResourceScalarPlan::Build(p));
 p=Base();p.resource_tracking_complete=false;assert(!Gen5ResourceScalarPlan::Build(p));
 p=Base();p.srt_plan_complete=false;assert(!Gen5ResourceScalarPlan::Build(p));
 p=Base();p.provenance.values.resize(65537);assert(!Gen5ResourceScalarPlan::Build(p));
 p=Base();p.provenance.values.resize(3701); // No reduction when ALL values are needed.
 p.srt.dynamic_reads.clear();for(unsigned i=0;i<3701;++i)p.srt.dynamic_reads.push_back(i);
 assert(!Gen5ResourceScalarPlan::Build(p));
 // The real cache with the new compile flag ON, not an evaluator-only double.
 Gen5ShaderReuseCache cache;
 p=Base();m.allowed=true;ud={0x1000,0,0,0x00100000,64,0};m.words[0x1000]=0x3000;
 Libs::Graphics::ShaderBufferResource descriptor;
 descriptor.fields[0]=0x3000;descriptor.fields[1]=ud[3];descriptor.fields[2]=ud[4];descriptor.fields[3]=ud[5];
 p.info.buffers[0].packed_stride=descriptor.PackedStride();
 p.info.buffers[0].descriptor_format=descriptor.Format();
 CompileResult original;original.program=p;original.spirv={0x7230203,123,456};
 std::array<uint32_t,4> code{1,2,3,4};Gen5ComputeCompileRequest request;
 request.shader_address=0x123400;request.code=code;request.user_data_count=6;
 request.read_memory=Memory::Read;request.read_memory_context=&m;
 std::shared_ptr<const std::vector<uint32_t>> module;
 request.immutable_spirv_output=&module;
 cache.Insert(request,original,0);
 for(unsigned i=0;i<500;++i){
  std::copy(ud.begin(),ud.end(),request.user_data.begin());request.user_data[4]=i+1;m.words[0x1000]=0x4000+i;
  CompileResult current;unsigned lds=99;Gen5ShaderReuseCache::BorrowedProgram owner;
  assert(cache.Find(request,current,lds,owner));assert(owner&&module&&current.spirv.empty());
  assert(owner.Get().provenance.values.size()==4096); // compile artifact NOT pruned
  assert(current.resources.buffers[0].dwords[0]==0x4000+i);
  assert(current.resources.buffers[0].dwords[2]==i+1 && lds==0);
 }
 m.allowed=false;
 {CompileResult current;unsigned lds=99;Gen5ShaderReuseCache::BorrowedProgram owner;
  assert(!cache.Find(request,current,lds,owner)&&!owner&&lds==99);}
 m.allowed=true;request.immutable_spirv_output=nullptr;
 {CompileResult current;unsigned lds=99;Gen5ShaderReuseCache::BorrowedProgram owner;
  assert(cache.Find(request,current,lds,owner)&&current.spirv==original.spirv);}
}
'''
        cache=block((ROOT/'src/executor/ps5_desktop/gen5_compute_recompiler.cpp').read_text(),
                    'class Gen5ShaderReuseCache {')+';\n'
        program=program.replace('int main(){',cache+'\nint main(){',1)
        with tempfile.TemporaryDirectory(prefix='lsx4-resource-scalar-plan-') as temp:
            cpp, exe = Path(temp)/'test.cpp', Path(temp)/'test.exe'
            cpp.write_text(program)
            if msvc:
                flags = ['/DFMT_HEADER_ONLY=1','/utf-8','/bigobj']+[f'/I{p}' for p in includes]
                flags += [str(cpp), *map(str,sources), f'/Fe:{exe}']
            else:
                flags = ['-DFMT_HEADER_ONLY=1']+[f'-I{p}' for p in includes]
                flags += [str(cpp), *map(str,sources), '-o',str(exe)]
            result = subprocess.run(compiler+flags,cwd=temp,env=env,capture_output=True,text=True,timeout=110)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            result = subprocess.run([str(exe)],cwd=temp,capture_output=True,text=True,timeout=30)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_original_validation_and_private_build_guards_remain(self):
        source=(ROOT/'src/executor/ps5_desktop/gen5_compute_recompiler.cpp').read_text()
        self.assertIn('entry.resource_plan && request.immutable_spirv_output',source)
        self.assertIn('IR::ValidateResourceSpecialization(entry.compiled.program, resources, &error)',source)
        self.assertIn('next.bytes += next.resource_plan->Bytes()',source)
        self.assertIn('materialized = IR::MaterializeResources(entry.compiled.program, runtime, resources, &error)',source)

if __name__=='__main__':unittest.main()
