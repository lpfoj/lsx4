"""Execute production clip/cull layout and SPIR-V emitters without a GPU.

Uses real Sirit serialization. The standalone TU extracts production emitter
bodies to avoid linking the entire emulator; shader arithmetic and interfaces
are checked from the resulting SPIR-V, not from source-text expectations.
"""
import copy
import importlib.util
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(os.environ.get('LSX4_CLIP_TEST_ROOT', Path(__file__).resolve().parents[1]))
BASE = Path(os.environ.get('LSX4_CLIP_BASE_ROOT', ROOT))
SHADER = Path('funnel-arm/src/shader_recompiler')

def read(path):
    p = ROOT / path
    return (p if p.exists() else BASE / path).read_text(encoding='utf-8')

def compiler_command():
    p = BASE / 'tests/test_ps4_shader_mbcnt_execution.py'
    spec = importlib.util.spec_from_file_location('mbcnt_compiler', p)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.compiler_command()

PREAMBLE = r'''
#include <algorithm>
#include <array>
#include <bit>
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <span>
#include <stdexcept>
#include <string>
#include <vector>
#include <sirit/sirit.h>
using u8=std::uint8_t; using u32=std::uint32_t; using u64=std::uint64_t; using s32=std::int32_t;
#define ASSERT(x) do { if (!(x)) throw std::runtime_error("contract: " #x); } while(false)
#define ASSERT_MSG(x, ...) ASSERT(x)
namespace AmdGpu {
struct VsOutputControl {
 bool vs_out_misc_enable{},use_vtx_point_size{},use_vtx_edge_flag{},use_vtx_gs_cut_flag{};
 bool use_vtx_kill_flag{},use_vtx_render_target_idx{},use_vtx_viewport_idx{};
 bool vs_out_ccdist0_enable{},vs_out_ccdist1_enable{};
 u32 clip{},cull{};
 bool IsClipDistEnabled(u32 i)const{return clip&(1U<<i);}
 bool IsCullDistEnabled(u32 i)const{return cull&(1U<<i);}
};
}
namespace Shader {
enum class Stage {Fragment,Vertex,Geometry,Export,Hull,Local,Compute};
enum class LogicalStage {Fragment,TessellationControl,TessellationEval,Vertex,Geometry,Compute};
enum class Output : u8 {None,PointSize,EdgeFlag,KillFlag,GsCutFlag,RenderTargetIndex,ViewportIndex,
    CullDist0,CullDist1,CullDist2,CullDist3,CullDist4,CullDist5,CullDist6,CullDist7,
    ClipDist0,ClipDist1,ClipDist2,ClipDist3,ClipDist4,ClipDist5,ClipDist6,ClipDist7};
using OutputMap=std::array<Output,4>;
struct OutputStage {u32 num_outputs{}; std::array<OutputMap,3> outputs{};};
struct RuntimeInfo { Stage stage{Stage::Vertex}; OutputStage vs_info{},gs_info{};};
struct FragmentRuntimeInfo {
 struct Input {u32 param_index{}; bool IsDefault() const{return false;}};
 u32 num_inputs{}; std::array<Input,32> inputs{}; bool clip_distance_emulation{};
};
namespace IR {enum class Attribute {ClipDistance,CullDistance,PointSize,RenderTargetIndex,ViewportIndex};}
struct Info {struct Stores {bool GetAny(IR::Attribute) const{return false;}} stores;};
}
'''

CONTEXT = r'''
namespace Shader::Backend::SPIRV {
using Sirit::Id;
struct EmitContext : Sirit::Module {
    Profile profile{}; RuntimeInfo runtime_info{}; Info info{};
    Stage stage{Stage::Vertex}; LogicalStage l_stage{LogicalStage::Vertex};
    std::array<Id,5> F32{},U32{};
    Id f32_zero_value{},output_position{},output_point_size{},output_layer{},output_viewport_index{};
    Id output_f32{},clip_distances{},cull_distances{};
    ClipCullDistanceLayout distance_layout{}; bool native_clip_distances{};
    std::vector<Id> interfaces;
    EmitContext() : Sirit::Module(0x10500) {
      F32[1]=TypeFloat(32); F32[4]=TypeVector(F32[1],4); U32[1]=TypeUInt(32);
      f32_zero_value=Constant(F32[1],0.0f); output_f32=TypePointer(spv::StorageClass::Output,F32[1]);
      AddCapability(spv::Capability::Shader);
    }
    Id ConstU32(u32 x){return Constant(U32[1],x);}
    Id DefineVariable(Id type,spv::BuiltIn builtin,spv::StorageClass storage,std::optional<Id> init={}) {
      Id id=AddGlobalVariable(TypePointer(storage,type),storage,init);
      Decorate(id,spv::Decoration::BuiltIn,builtin); interfaces.push_back(id);return id;
    }
    void DefineVertexBlock();
};
void StorePlane(EmitContext& ctx, IR::Attribute attr, Id value, u32 element) {
    const auto op_store=[&](Id pointer){ctx.OpStore(pointer,value);};
    switch(attr) {
STORE_CASES
    default: throw std::runtime_error("unexpected output");
    }
}
}
'''

HARNESS = r'''
using namespace Shader;
using namespace Shader::Backend::SPIRV;
void save(const std::string& path,const std::vector<u32>& words){
 std::ofstream f(path,std::ios::binary);f.write((const char*)words.data(),words.size()*4);
}
RuntimeInfo runtime_for(u8 clip,u8 cull) {
 RuntimeInfo r; r.vs_info.num_outputs=2;
 for(u32 i=0;i<8;++i) r.vs_info.outputs[i/4][i%4]=
   (clip&(1U<<i))?Output(u32(Output::ClipDist0)+i):
   (cull&(1U<<i))?Output(u32(Output::CullDist0)+i):Output::None;
 return r;
}
int main(int argc,char**argv) {
 ASSERT(argc==2); const std::string out=argv[1];
 static_assert(sizeof(Profile)==64);
 unsigned layouts=0;
 for(u32 clip=0;clip<256;++clip) for(u32 cull=0;cull<256;++cull) for(u32 groups=0;groups<4;++groups) {
   AmdGpu::VsOutputControl ctl{};ctl.clip=clip;ctl.cull=cull;ctl.vs_out_misc_enable=true;
   ctl.vs_out_ccdist0_enable=groups&1;ctl.vs_out_ccdist1_enable=groups&2;
   RuntimeInfo r;r.vs_info.num_outputs=MapOutputs(r.vs_info.outputs,ctl);
   auto d=ClipCullDistanceLayout::FromRuntime(r);u32 enabled=(groups&1?15:0)|(groups&2?240:0);
   ASSERT(d.clip_mask==(clip&enabled));ASSERT(d.cull_mask==(cull&~clip&enabled));
   ASSERT(d.Fits(8,8,8));
 }
 for(u32 clip=0;clip<256;++clip) for(u32 cull=0;cull<256;++cull) {
   if(clip&cull) continue;
   auto r=runtime_for(clip,cull); auto d=ClipCullDistanceLayout::FromRuntime(r);
   ASSERT(d.clip_mask==clip && d.cull_mask==cull && d.Fits(8,8,8));
   unsigned nc=0,nu=0;
   for(u32 i=0;i<8;++i){
     if(clip&(1U<<i)) ASSERT(ClipCullDistanceLayout::PackedIndex(d.clip_mask,i)==nc++);
     if(cull&(1U<<i)) ASSERT(ClipCullDistanceLayout::PackedIndex(d.cull_mask,i)==nu++);
   }
   ASSERT(d.ClipCount()==nc && d.CullCount()==nu);
   r.stage=Stage::Geometry;r.gs_info=r.vs_info;
   auto g=ClipCullDistanceLayout::FromRuntime(r); ASSERT(g.clip_mask==clip&&g.cull_mask==cull);
   ++layouts;
 }
 const std::array<std::array<u8,2>,7> cases{{{0,0},{255,0},{0,255},{5,10},{128,64},{85,170},{1,128}}};
 for(auto masks:cases){
   const std::string prefix=out+"/"+std::to_string(masks[0])+"-"+std::to_string(masks[1]);
   auto runtime=runtime_for(masks[0],masks[1]);
   auto distances=ClipCullDistanceLayout::FromRuntime(runtime);
   EmitContext c;c.runtime_info=runtime;c.DefineVertexBlock();
   const Id voidid=c.TypeVoid();const Id fn=c.OpFunction(voidid,spv::FunctionControlMask::MaskNone,c.TypeFunction(voidid));
   c.AddEntryPoint(spv::ExecutionModel::Vertex,fn,"main",c.interfaces);c.AddLabel(c.OpLabel());
   for(u32 i=0;i<8;++i){
     if(masks[0]&(1U<<i)) StorePlane(c,IR::Attribute::ClipDistance,c.Constant(c.F32[1],float(i)+0.25f),i);
     if(masks[1]&(1U<<i)) StorePlane(c,IR::Attribute::CullDistance,c.Constant(c.F32[1],-float(i)-0.5f),i);
   }
   c.OpReturn();c.OpFunctionEnd();save(prefix+"-vs.spv",c.Assemble());
   FragmentRuntimeInfo fs;
   save(prefix+"-rect.spv",EmitAuxilaryTessShader(AuxShaderType::RectListTCS,fs,distances,0x10500));
   save(prefix+"-quad.spv",EmitAuxilaryTessShader(AuxShaderType::QuadListTCS,fs,distances,0x10500));
   save(prefix+"-tes.spv",EmitAuxilaryTessShader(AuxShaderType::PassthroughTES,fs,distances,0x10500));
 }
 for(const bool cull:{false,true}) {
   EmitContext c;c.runtime_info=runtime_for(cull?0:1,cull?1:0);
   if(cull)c.profile.max_cull_distances=0;else c.profile.max_clip_distances=0;
   bool refused=false;try{c.DefineVertexBlock();}catch(const std::runtime_error&){refused=true;}ASSERT(refused);
 }
 EmitContext c;c.runtime_info=runtime_for(5,10);c.profile.max_combined_clip_cull_distances=3;
 bool refused=false;try{c.DefineVertexBlock();}catch(const std::runtime_error&){refused=true;}ASSERT(refused);
 std::printf("production HW maps=262144, layouts=%u, shader modules=28, unsupported capability/limit refusal PASS\n",layouts);
}
'''

class Spirv:
    def __init__(self,path):
        words=struct.unpack('<'+'I'*(path.stat().st_size//4),path.read_bytes())
        assert words[0]==0x07230203
        grammar=json.loads((BASE/'externals/sirit/externals/SPIRV-Headers/include/spirv/unified1/spirv.core.grammar.json').read_text())
        names={i['opcode']:i['opname'] for i in grammar['instructions']}
        self.instructions=[]
        offset=5
        while offset<len(words):
            n=words[offset]>>16; assert n
            self.instructions.append((names[words[offset]&65535],list(words[offset+1:offset+n])))
            offset+=n
        self.types={};self.constants={};self.vars={};self.builtins={};self.memberbuiltins={};self.caps=set()
        for op,a in self.instructions:
            if op.startswith('OpType'):self.types[a[0]]=(op,a[1:])
            elif op=='OpConstant':
                typ=self.types[a[0]][0]
                self.constants[a[1]]=struct.unpack('<f',struct.pack('<I',a[2]))[0] if typ=='OpTypeFloat' else a[2]
            elif op=='OpConstantComposite':self.constants[a[1]]=[self.constants[i] for i in a[2:]]
            elif op=='OpVariable':self.vars[a[1]]=(a[0],a[2],a[3] if len(a)>3 else None)
            elif op=='OpDecorate' and a[1]==11:self.builtins[a[0]]=a[2]
            elif op=='OpMemberDecorate' and a[2]==11:self.memberbuiltins[(a[0],a[1])]=a[3]
            elif op=='OpCapability':self.caps.add(a[0])

    def shape(self,typeid):
        op,a=self.types[typeid]
        if op=='OpTypePointer':return self.shape(a[1])
        if op=='OpTypeArray':return [self.constants[a[1]],self.shape(a[0])]
        if op=='OpTypeStruct':return tuple(self.shape(i) for i in a)
        if op=='OpTypeVector':return [a[1],self.shape(a[0])]
        return op

    def interfaces(self,storage):
        return {self.builtins[v]:self.shape(t) for v,(t,s,_) in self.vars.items()
                if s==storage and v in self.builtins and self.builtins[v] in (3,4)}

    def execute(self,inputs):
        def zero(shape):
            if isinstance(shape,(list,tuple)):
                if isinstance(shape,list):return [zero(shape[1]) for _ in range(shape[0])]
                return [zero(s) for s in shape]
            return 0
        values=copy.deepcopy(self.constants); memory={}
        for v,(typeid,storage,init) in self.vars.items():
            memory[v]=copy.deepcopy(values[init]) if init else zero(self.shape(typeid))
            values[v]=(v,[])
            if storage==1:
                if v in self.builtins:
                    memory[v]=copy.deepcopy(inputs[self.builtins[v]])
                else:

                    memory[v]=[[copy.deepcopy(p)] for p in inputs['positions']]
        def load(pointer):
            var,indices=pointer;value=memory[var]
            for index in indices:value=value[int(index)]
            return copy.deepcopy(value)
        def store(pointer,value):
            var,indices=pointer
            if not indices:memory[var]=copy.deepcopy(value);return
            target=memory[var]
            for index in indices[:-1]:target=target[int(index)]
            target[int(indices[-1])]=copy.deepcopy(value)
        def binary(x,y,f):
            if isinstance(x,list):return [binary(a,b,f) for a,b in zip(x,y)]
            return f(x,y)
        for op,a in self.instructions:
            if op=='OpAccessChain':values[a[1]]=(values[a[2]][0],values[a[2]][1]+[values[x] for x in a[3:]])
            elif op=='OpLoad':values[a[1]]=load(values[a[2]])
            elif op=='OpStore':store(values[a[0]],values[a[1]])
            elif op=='OpVectorShuffle':values[a[1]]=[(values[a[2]]+values[a[3]])[i] for i in a[4:]]
            elif op=='OpCompositeExtract':
                v=values[a[2]]
                for i in a[3:]:v=v[i]
                values[a[1]]=v
            elif op=='OpSelect':values[a[1]]=copy.deepcopy(values[a[3]] if values[a[2]] else values[a[4]])
            elif op=='OpVectorTimesScalar':values[a[1]]=[x*values[a[3]] for x in values[a[2]]]
            elif op in ('OpFAdd','OpFMul','OpIAdd','OpSMod','OpFOrdEqual','OpIEqual','OpLogicalAnd','OpLogicalOr','OpFOrdGreaterThanEqual'):
                functions={'OpFAdd':lambda x,y:x+y,'OpFMul':lambda x,y:x*y,'OpIAdd':lambda x,y:x+y,
                    'OpSMod':lambda x,y:x%y,'OpFOrdEqual':lambda x,y:x==y,'OpIEqual':lambda x,y:x==y,
                    'OpLogicalAnd':lambda x,y:x and y,'OpLogicalOr':lambda x,y:x or y,'OpFOrdGreaterThanEqual':lambda x,y:x>=y}
                values[a[1]]=binary(values[a[2]],values[a[3]],functions[op])
            elif op in ('OpLabel','OpReturn','OpFunction','OpFunctionEnd','OpVariable') or op.startswith(('OpType','OpConstant')):pass
            elif op in ('OpCapability','OpMemoryModel','OpEntryPoint','OpExecutionMode','OpDecorate','OpMemberDecorate','OpName','OpMemberName','OpSource','OpString','OpExtension','OpExtInstImport'):pass
            else:raise AssertionError('unimplemented executed instruction '+op)
        result={self.builtins[v]:memory[v] for v,(_,s,_) in self.vars.items() if s==3 and v in self.builtins}
        blocks=[memory[v] for v,(_,s,_) in self.vars.items() if s==3 and v not in self.builtins]
        if blocks:result['positions']=blocks[0]
        return result

class ClipCullExecutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory(prefix='lsx4-clip-cull-');cls.directory=Path(cls.temp.name)
        header=read(SHADER/'clip_cull_distance.h');header=header[header.index('namespace Shader {'):]
        profile=read(SHADER/'profile.h');profile=profile[profile.index('namespace Shader {'):]
        quad=read(SHADER/'backend/spirv/emit_spirv_quad_rect.cpp');quad=quad[quad.index('namespace Shader::Backend::SPIRV {'):]
        declaration=read(SHADER/'backend/spirv/emit_spirv_quad_rect.h')
        declaration=declaration[declaration.index('namespace Shader::Backend::SPIRV {'):]
        context=read(SHADER/'backend/spirv/spirv_emit_context.cpp')
        context=context[context.index('void EmitContext::DefineVertexBlock()'):context.index('void EmitContext::DefineOutputs()')]
        stores=read(SHADER/'backend/spirv/emit_spirv_context_get_set.cpp')
        stores=stores[stores.index('    case IR::Attribute::ClipDistance: {'):stores.index('    case IR::Attribute::PointSize:',stores.index('    case IR::Attribute::ClipDistance: {'))]
        mapping=read(Path('funnel-arm/src/video_core/renderer_vulkan/vk_pipeline_cache.cpp'))
        mapping=mapping[mapping.index('static u32 MapOutputs('):mapping.index('const Shader::RuntimeInfo* PipelineCache::BuildRuntimeInfo')]
        cpp=cls.directory/'test.cpp';cpp.write_text(PREAMBLE+profile+header+declaration+
            CONTEXT.replace('STORE_CASES',stores)+'namespace Shader::Backend::SPIRV {\n'+context+'\n}\n'+quad+HARNESS,encoding='utf-8')
        cpp.write_text(cpp.read_text(encoding='utf-8').replace(HARNESS,'using namespace Shader;\n'+mapping+HARNESS),encoding='utf-8')
        command,env,msvc=compiler_command()
        if msvc:command=[x.replace('/std:c++20','/std:c++latest') for x in command]
        sirit=BASE/'externals/sirit'; includes=[sirit/'include',sirit/'src',sirit/'externals/SPIRV-Headers/include']
        sources=list((sirit/'src').glob('*.cpp'))+list((sirit/'src/instructions').glob('*.cpp'))
        exe=cls.directory/('test.exe' if os.name=='nt' else 'test')
        args=command+[('/I' if msvc else '-I')+str(p) for p in includes]+[str(cpp)]+list(map(str,sources))
        args += [f'/Fe:{exe}'] if msvc else ['-o',str(exe)]
        compiled=subprocess.run(args,cwd=cls.directory,env=env,capture_output=True,text=True)
        if compiled.returncode:raise AssertionError(compiled.stdout+compiled.stderr)
        result=subprocess.run([str(exe),str(cls.directory)],capture_output=True,text=True)
        if result.returncode:raise AssertionError(result.stdout+result.stderr)
        print(result.stdout.strip())

    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()

    def test_native_array_sizes_and_store_indices(self):
        for path in self.directory.glob('*-vs.spv'):
            clip,cull=map(int,path.stem.split('-')[:2]);module=Spirv(path)
            interface=module.interfaces(3)
            for builtin,mask in ((3,clip),(4,cull)):
                if mask:
                    self.assertEqual(interface[builtin],[mask.bit_count(),'OpTypeFloat'])
                    self.assertIn(32 if builtin==3 else 33,module.caps)
                else:self.assertNotIn(builtin,interface)
            result=module.execute({})
            self.assertEqual(result.get(3,[]),[i+0.25 for i in range(8) if clip&(1<<i)])
            self.assertEqual(result.get(4,[]),[-i-0.5 for i in range(8) if cull&(1<<i)])

    def test_generated_interfaces_and_plane_values(self):
        for path in self.directory.glob('*-vs.spv'):
            prefix=path.stem[:-3];clip,cull=map(int,prefix.split('-'))
            vs=Spirv(path);rect=Spirv(self.directory/(prefix+'-rect.spv'));quad=Spirv(self.directory/(prefix+'-quad.spv'));tes=Spirv(self.directory/(prefix+'-tes.spv'))
            for builtin,count in ((3,clip.bit_count()),(4,cull.bit_count())):
                if not count:
                    for m in (rect,quad,tes):self.assertNotIn(builtin,m.interfaces(3))
                    continue
                leaf=vs.interfaces(3)[builtin]
                for m in (rect,quad):
                    self.assertEqual(m.interfaces(1)[builtin],[32,leaf]);self.assertEqual(m.interfaces(3)[builtin],[4,leaf])
                self.assertEqual(tes.interfaces(1)[builtin],[32,leaf]);self.assertEqual(tes.interfaces(3)[builtin],leaf)


            positions=[[0.,0.,.2,-1.],[2.,0.,.4,1.],[2.,2.,.6,1.],[0.,2.,.8,1.]]
            source={3:[[100*v+i-.75 for i in range(clip.bit_count())] for v in range(4)],
                    4:[[-20*v-i+.5 for i in range(cull.bit_count())] for v in range(4)],'positions':positions}
            for invocation,index in enumerate((1,2,0,3)):
                result=quad.execute(source|{8:invocation})
                self.assertEqual(result['positions'][invocation][0],positions[index])
                for builtin,count in ((3,clip.bit_count()),(4,cull.bit_count())):
                    if count:self.assertEqual(result[builtin][invocation],source[builtin][index])


            for invocation,index in enumerate((1,2,0,3)):
                result=rect.execute(source|{8:invocation})
                expected_position=positions[index] if invocation<3 else [positions[0][i]-positions[1][i]+positions[2][i] for i in range(4)]
                self.assertEqual(result['positions'][invocation][0],expected_position)
                for builtin,count in ((3,clip.bit_count()),(4,cull.bit_count())):
                    if count:
                        expected=source[builtin][index] if invocation<3 else [source[builtin][0][i]-source[builtin][1][i]+source[builtin][2][i] for i in range(count)]
                        self.assertEqual(result[builtin][invocation],expected)
            for index,coord in enumerate(((0.,0.,0.),(1.,0.,0.),(0.,1.,0.),(1.,1.,0.))):
                result=tes.execute(source|{13:list(coord)})
                self.assertEqual(result['positions'][0],positions[index])
                for builtin,count in ((3,clip.bit_count()),(4,cull.bit_count())):
                    if count:self.assertEqual(result[builtin],source[builtin][index])

if __name__=='__main__':unittest.main()
