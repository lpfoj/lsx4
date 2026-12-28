"""Execute PS4 interpolation translation/transport and validate generated SPIR-V."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class GeometryBarycentricExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_resource_comparison_ignores_padding_not_resource_state(self):
        source = (ROOT/'funnel-arm/src/shader_recompiler/manual_interpolation_contract.h').read_text()
        contract = source[source.index('namespace Shader {'):]
        self.execute(r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cstring>
#include <cstdint>
#include <type_traits>
#include <vector>
using u32=uint32_t;
namespace Shader {
struct Buffer {u32 sharp_idx{},used_types{};std::array<u32,4> inline_cbuf{};
 u32 buffer_type{};unsigned char instance_attrib{};bool is_written{},is_formatted{};};
struct Image {u32 sharp_idx{};bool is_depth{},is_atomic{},is_array{},is_written{},is_r128{};
 u32 mip_fallback_mode{},constant_mip_index{};};
struct Sampler {u32 sharp_idx{};std::array<u32,4> inline_sampler{};
 u32 is_inline_sampler:1;u32 associated_image:4;u32 disable_aniso:1;};
struct Fmask {u32 sharp_idx{};};
struct Node {int parent{};u32 ptr_off_dw{};};
struct Copy {u32 node{},src_off_dw{},dst_off_dw{};};
struct Info {
 u32 stage{},l_stage{},pgm_hash{},pgm_base{};struct {u32 mask{};} ud_mask;
 bool uses_dma{},has_fetch_shader{};u32 mrt_mask{},fetch_shader_sgpr_base{};
 int tess_consts_dword_offset{},tess_consts_ptr_base{};
 std::vector<Buffer> buffers{1};std::vector<Image> images{1};
 std::vector<Sampler> samplers{1};std::vector<Fmask> fmasks{1};
 std::vector<u32> data{0,1,2};const auto& FlattenedUserData()const{return data;}
 struct {u32 flattened_bufsize_dw=3;bool walker_func=false;
 std::vector<Node> portable_nodes{1};std::vector<Copy> portable_copies{1};}srt_info;
};
}
''' + contract + r'''
int main() {
 using namespace Shader;Info a,b;
 // Poison only ABI padding/unused bitfields, then restore all semantic members.
 auto& x=b.images[0];std::memset(&x,0xa5,sizeof(x));x.sharp_idx=0;
 x.is_depth=x.is_atomic=x.is_array=x.is_written=x.is_r128=false;
 x.mip_fallback_mode=x.constant_mip_index=0;
 auto& s=b.samplers[0];std::memset(&s,0x5a,sizeof(s));s.sharp_idx=0;s.inline_sampler={};
 s.is_inline_sampler=s.associated_image=s.disable_aniso=0;
 assert(std::memcmp(&a.images[0],&b.images[0],sizeof(Image))!=0);
 assert(SameInterpolationResources(a,b));
 const Info baseline=b;
 #define DIFFERENT(change,bit) b=baseline;change;assert(InterpolationResourceMismatchMask(a,b)==(1u<<bit));
 DIFFERENT(b.pgm_base=1,0)
 DIFFERENT(b.buffers[0].inline_cbuf[2]=1,1)
 DIFFERENT(b.buffers[0].used_types=1,1)
 DIFFERENT(b.buffers[0].is_written=true,1)
 DIFFERENT(b.images[0].is_r128=true,2)
 DIFFERENT(b.images[0].constant_mip_index=1,2)
 DIFFERENT(b.samplers[0].inline_sampler[3]=1,3)
 DIFFERENT(b.samplers[0].associated_image=1,3)
 DIFFERENT(b.fmasks[0].sharp_idx=1,4)
 DIFFERENT(b.data[1]=5,5)
 DIFFERENT(b.srt_info.flattened_bufsize_dw=9,6)
 DIFFERENT(b.srt_info.portable_nodes[0].parent=1,7)
 DIFFERENT(b.srt_info.portable_copies[0].dst_off_dw=1,8)
 b=baseline;a.srt_info.portable_nodes.clear();b.srt_info.portable_nodes.clear();
 b.srt_info.walker_func=true;assert(InterpolationResourceMismatchMask(a,b)==(1u<<9));
}
''')

    def test_production_mov_raw_vertices_coefficients_and_baseline(self):
        source = (ROOT/'funnel-arm/src/shader_recompiler/frontend/translate/vector_interpolation.cpp').read_text()
        function = execution.block(source, 'void Translator::V_INTERP_MOV_F32(')
        self.execute(r'''
#include <array>
#include <bit>
#include <cassert>
#include <cstdint>
using u32=uint32_t;
#define ASSERT(c) assert(c)
namespace IR { using F32=float; enum class Attribute {Param0};
Attribute operator+(Attribute a,u32 b){return Attribute(u32(a)+b);}}
enum class Qualifier {None,PerVertex,Flat};
struct GcnInst {
 struct {struct {u32 attr=0,chan=0;} vintrp;} control;
 struct Operand {u32 code=0;}; std::array<Operand,1> src{},dst{};
};
constexpr std::array DefaultValTable={std::array{0.f,0.f,0.f,0.f},std::array{0.f,0.f,0.f,1.f},
 std::array{1.f,1.f,1.f,0.f},std::array{1.f,1.f,1.f,1.f}};
struct Translator {
 struct { bool emit_geometry_interpolation=false, supports_amd_shader_explicit_vertex_parameter=false,
 supports_fragment_shader_barycentric=false,has_incomplete_fragment_shader_barycentric=false;} profile;
 struct Input {bool is_default=false,is_flat=true;u32 default_value=0;
 bool IsDefault()const{return is_default&&!is_flat;}};
 struct {struct {std::array<Input,32> inputs;}fs_info;} runtime_info;
 struct {struct Interp {Qualifier primary=Qualifier::None;};std::array<Interp,32> fs_interpolation;}info;
 struct Emitter {std::array<float,3> vertices{};unsigned reads=0;
 float GetAttribute(IR::Attribute,u32,u32 index=0){++reads;return vertices.at(index);}
 float FPSub(float a,float b){return a-b;}float Imm32(float a){return a;}}ir;
 float result=0;void SetDst(GcnInst::Operand,float x){result=x;}
 void V_INTERP_MOV_F32(const GcnInst&);
};
''' + function + r'''
int main(){
 Translator t;GcnInst i;t.ir.vertices={10,14,26};
 // Existing unsupported-host path is unchanged, including its Flat qualifier.
 for(u32 s=0;s<3;++s){i.src[0].code=s;t.V_INTERP_MOV_F32(i);assert(t.result==10);}
 assert(t.info.fs_interpolation[0].primary==Qualifier::Flat);
 t.profile.emit_geometry_interpolation=true;
 // Non-passthrough inputs expose coefficients P10/P20/P0.
 const std::array<float,3> coefficients{4,16,10};
 for(u32 s=0;s<3;++s){i.src[0].code=s;t.V_INTERP_MOV_F32(i);assert(t.result==coefficients[s]);}
 // Passthrough raw bit patterns must NOT be subtracted or smoothed before unpacking.
 t.runtime_info.fs_info.inputs[0].is_default=true;
 const std::array<u32,3> raw{0x7fc12345,0x3c004000,0xbeefc001};
 for(u32 v=0;v<3;++v)t.ir.vertices[v]=std::bit_cast<float>(raw[v]);
 for(u32 s=0;s<3;++s){i.src[0].code=s;t.V_INTERP_MOV_F32(i);
 assert(std::bit_cast<u32>(t.result)==raw[(s+1)%3]);}
 assert(t.info.fs_interpolation[0].primary==Qualifier::PerVertex);
 auto& input=t.runtime_info.fs_info.inputs[0];input.is_flat=false;input.default_value=1;
 i.control.vintrp.chan=3;auto reads=t.ir.reads;t.V_INTERP_MOV_F32(i);
 assert(t.result==1 && reads==t.ir.reads);
 // Native feature branch retains the established behavior, not the experiment.
 t.profile.emit_geometry_interpolation=false;t.profile.supports_fragment_shader_barycentric=true;
 input.is_flat=true;
 for(u32 s=0;s<3;++s){i.src[0].code=s;t.V_INTERP_MOV_F32(i);
 assert(std::bit_cast<u32>(t.result)==raw[(s+1)%3]);}
}
''')

    def test_integration_keeps_intermediate_owned_and_out_of_driver(self):
        cache=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_pipeline_cache.cpp').read_text()
        pipeline=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_graphics_pipeline.cpp').read_text()
        storage=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_pipeline_serialization.cpp').read_text()
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled("run-diagnostic-geometry-interpolation")',cache)
        self.assertIn('Shader::SameInterpolationResources(info, alternate_info)',cache)
        self.assertIn('PrepareGeometryInterpolation(*optimized_info, payload->source_runtime_info',cache)
        self.assertIn('make_module(lowered.pixel)',pipeline)
        self.assertIn('make_module(lowered.geometry)',pipeline)
        self.assertNotIn('make_module(*bridge_fs',pipeline)
        self.assertIn('baseline_info.pStages = baseline_shader_stages.data()',pipeline)
        self.assertIn('pipeline_result != vk::Result::eErrorDeviceLost',pipeline)
        warmup=execution.block(storage,'void PipelineCache::WarmUp()')
        self.assertLess(warmup.index('if (profile.geometry_barycentric_bridge)'),warmup.index('Storage::DataBase::Instance().Open'))

    def test_production_optional_pipeline_failure_falls_back_atomically(self):
        source=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_graphics_pipeline.cpp').read_text()
        policy=execution.block(source,'    if (geometry_interpolation && pipeline_result != vk::Result::eSuccess &&')
        self.execute(r'''
#include <cassert>
#include <cstdint>
#include <utility>
#include <vector>
using u32=uint32_t;
#define LOG_WARNING(...) ((void)0)
namespace vk {enum class Result {eSuccess,ePipelineCompileRequired,eErrorDeviceLost,eErrorUnknown};}
struct PipelineInfo {u32 stageCount;const int* pStages;};
struct Device {unsigned calls=0;const int* expected;vk::Result result=vk::Result::eSuccess;
 struct Outcome {vk::Result result;int value;};
 Outcome createGraphicsPipelineUnique(int,const PipelineInfo& p){++calls;
 assert(p.stageCount==2 && p.pStages==expected);return {result,99};}};
int main(){
 for(auto failure:{vk::Result::eSuccess,vk::Result::ePipelineCompileRequired,
                   vk::Result::eErrorDeviceLost,vk::Result::eErrorUnknown}) {
  const std::vector<int> baseline_shader_stages{1,2};const int alternate[]{1,3,4};
  PipelineInfo pipeline_info{3,alternate};Device device{0,baseline_shader_stages.data()};
  int pipeline_cache=0,pipe=42,pipeline_hash=7;bool geometry_interpolation=true;
  auto pipeline_result=failure;
''' + policy + r'''
  if(failure==vk::Result::eErrorUnknown){assert(device.calls==1 && pipe==99 &&
       pipeline_result==vk::Result::eSuccess && !geometry_interpolation);}
  else {assert(device.calls==0 && pipe==42 && pipeline_result==failure && geometry_interpolation);}
 }
}
''')

    def test_real_spirv_scalar_vec3_vec4_transport_validates(self):
        compiler, env, msvc = execution.compiler_command()
        sdk = Path(os.environ.get('LOCALAPPDATA', ''))/'Android/Sdk/ndk'
        candidates = list(sdk.glob('*/shader-tools/windows-x86_64/glslc.exe'))
        glslc = shutil.which('glslc') or (str(candidates[-1]) if candidates else None)
        validator = shutil.which('spirv-val') or (str(Path(glslc).with_name('spirv-val.exe')) if glslc else None)
        if not glslc or not validator or not Path(validator).is_file():
            self.skipTest('glslc and spirv-val are required for SPIR-V validation')
        with tempfile.TemporaryDirectory(prefix='lsx4-manual-interpolation-') as directory:
            base=Path(directory)
            (base/'input.vert').write_text('''#version 450
out gl_PerVertex { vec4 gl_Position; };
layout(location=0) out vec4 packed;
layout(location=1) out vec3 normal;
layout(location=2) out float roughness;
void main() {
    gl_Position=vec4(gl_VertexIndex==1?1:-1, gl_VertexIndex==2?1:-1, 0, 1);
    packed=vec4(uintBitsToFloat(packHalf2x16(vec2(gl_VertexIndex, 2))));
    normal=vec3(gl_VertexIndex, 1, 2);
    roughness=float(gl_VertexIndex)*0.25;
}
''')
            (base/'input.frag').write_text('''#version 450
#extension GL_EXT_fragment_shader_barycentric : require
layout(location=0) pervertexEXT in vec4 packed[3];
layout(location=1) pervertexEXT in vec3 normal[3];
layout(location=2) pervertexEXT in float roughness[3];
layout(location=0) out vec4 color;
void main() {
    vec3 b=gl_BaryCoordEXT;
    vec2 uv=unpackHalf2x16(floatBitsToUint(packed[0].x))*b.x +
            unpackHalf2x16(floatBitsToUint(packed[1].x))*b.y +
            unpackHalf2x16(floatBitsToUint(packed[2].x))*b.z;
    vec3 n=normal[0]*b.x+normal[1]*b.y+normal[2]*b.z;
    float r=roughness[0]*b.x+roughness[1]*b.y+roughness[2]*b.z;
    color=vec4(uv,n.x,r);
}
''')
            def run(command):
                result=subprocess.run(command,cwd=base,env=env,capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                return result
            for stage in ('vert','frag'):
                run([glslc,'--target-env=vulkan1.1',str(base/f'input.{stage}'),'-o',str(base/f'{stage}.spv')])
            header=(ROOT/'funnel-arm/src/shader_recompiler/backend/spirv/manual_interpolation_split.h').as_posix()
            (base/'lower.cpp').write_text('#include "'+header+'"\n'+r'''
#include <fstream>
#include <cassert>
using namespace Shader::Backend::SPIRV;
std::vector<uint32_t> load(const char* name) {
 std::ifstream f(name,std::ios::binary|std::ios::ate);auto bytes=f.tellg();assert(bytes>0 && bytes%4==0);
 std::vector<uint32_t> out(size_t(bytes)/4);f.seekg(0);f.read((char*)out.data(),bytes);return out;
}
void save(const char* name,const std::vector<uint32_t>& words) {
 std::ofstream f(name,std::ios::binary);f.write((char*)words.data(),words.size()*4);assert(f.good());
}
int main() {
 auto vs=load("vert.spv"), ps=load("frag.spv");ManualInterpolationGeometry out;std::string error;
 assert(LowerManualInterpolationWithGeometry(vs,ps,3,{128,128,1024,256,128},out,error));
 save("lowered.frag.spv",out.pixel);save("bridge.geom.spv",out.geometry);
 assert(SplitManualInterpolationInterface(out));
 save("split.frag.spv",out.pixel);save("split.geom.spv",out.geometry);
 const auto unchanged_fragment=out.pixel;
 assert(LowerManualInterpolationWithGeometry(vs,ps,3,{128,128,1024,256,128},out,error));
 const auto baseline=out;
 assert(LowerManualInterpolationWithGeometry(vs,ps,3,{128,128,1024,256,128},out,error,true));
 assert(out.pixel==baseline.pixel); // Observer cannot modify material code.
 save("observed.geom.spv",out.geometry);
 assert(LowerManualInterpolationWithGeometry(vs,ps,3,{128,128,1024,256,128},out,error,false));
 assert(out.geometry==baseline.geometry); // Default path remains byte-identical.
}
''')
            exe=base/'lower.exe'
            include=str(ROOT/'funnel-arm/src')
            args=[f'/I{include}',str(base/'lower.cpp'),f'/Fe:{exe}'] if msvc else ['-I',include,str(base/'lower.cpp'),'-o',str(exe)]
            run(compiler+args)
            run([str(exe)])
            for module in ('vert.spv','frag.spv','lowered.frag.spv','bridge.geom.spv','split.frag.spv','split.geom.spv','observed.geom.spv'):
                run([validator,'--target-env','vulkan1.1',str(base/module)])



            fragment=(base/'input.frag').read_text()
            for kind in ('vec2','float'):
                narrower=fragment.replace('in vec3 normal[3]',f'in {kind} normal[3]')
                narrower=narrower.replace('vec3 n=',f'{kind} n=')
                if kind=='float':
                    narrower=narrower.replace('vec4(uv,n.x,r)','vec4(uv,n,r)')
                (base/'input.frag').write_text(narrower)
                run([glslc,'--target-env=vulkan1.1',str(base/'input.frag'),'-o',str(base/'frag.spv')])
                run([str(exe)])
                for module in ('lowered.frag.spv','bridge.geom.spv','split.frag.spv','split.geom.spv','observed.geom.spv'):
                    run([validator,'--target-env','vulkan1.1',str(base/module)])

    def test_actual_bridge_preserves_all_vertices_and_rejects_unsupported_interfaces(self):
        self.execute('#include "'+(ROOT/'funnel-arm/src/shader_recompiler/backend/spirv/manual_interpolation_split.h').as_posix()+'"\n'+r'''
#include <cassert>
using namespace Shader::Backend::SPIRV;
using namespace Shader::Backend::SPIRV::ManualInterpolationDetail;
Words vertex() {
 Words w{0x07230203,0x10300,0,100,0};
 Emit(w,15,{0,90,0x6e69616d,0,8,10,11});
 Emit(w,71,{4,2});Emit(w,72,{4,0,11,0});Emit(w,71,{10,30,0});Emit(w,71,{11,30,1});
 Emit(w,22,{1,32});Emit(w,23,{2,1,4});Emit(w,30,{4,2});
 Emit(w,32,{5,3,4});Emit(w,32,{6,3,2});Emit(w,59,{5,8,3});
 Emit(w,59,{6,10,3});Emit(w,59,{6,11,3});return w;
}
Words pixel() {
 Words w{0x07230203,0x10300,0,100,0};
 Emit(w,17,{1});Emit(w,17,{5284});Emit(w,15,{4,90,0x6e69616d,0,7,10,11,13});
 Emit(w,71,{7,30,0});Emit(w,71,{7,5285});Emit(w,71,{10,11,5286});Emit(w,71,{11,11,5287});
 Emit(w,71,{13,30,1});
 Emit(w,22,{1,32});Emit(w,23,{2,1,4});Emit(w,21,{3,32,0});Emit(w,43,{3,4,3});
 Emit(w,28,{5,2,4});Emit(w,32,{6,1,5});Emit(w,59,{6,7,1});
 Emit(w,23,{8,1,3});Emit(w,32,{9,1,8});Emit(w,59,{9,10,1});Emit(w,59,{9,11,1});
 Emit(w,32,{12,1,2});Emit(w,59,{12,13,1});return w;
}
int main() {
 const auto vs=vertex(),ps=pixel();ManualInterpolationGeometry out;std::string error;
 const ManualInterpolationGeometryLimits limits{128,128,1024,256,112};
 assert(LowerManualInterpolationWithGeometry(vs,ps,4,limits,out,error));
 assert(out.input_components==12 && out.fragment_components==24 && out.output_components==28);
 // Actual VkPrimitiveTopology values: list, strip, fan. AMD list=4 is different.
 for(auto prim:{3u,4u,5u})assert(LowerManualInterpolationWithGeometry(vs,ps,prim,limits,out,error));
 const auto original=out.geometry;
 for(auto prim:{0u,1u,2u,6u,7u,8u,9u,10u}) {
  assert(!LowerManualInterpolationWithGeometry(vs,ps,prim,limits,out,error));assert(out.geometry==original);
 }
 for(unsigned which=0;which<5;++which) {
  auto low=limits;
  if(which==0)low.input_components=11;
  if(which==1)low.output_components=27;
  if(which==2)low.total_output_components=83;
  if(which==3)low.output_vertices=2;
  if(which==4)low.fragment_input_components=23;
  assert(!LowerManualInterpolationWithGeometry(vs,ps,4,low,out,error));assert(out.geometry==original);
 }
 auto bad=ps;Emit(bad,71,{7,16});assert(!LowerManualInterpolationWithGeometry(vs,bad,4,limits,out,error));
 bad=ps;Emit(bad,71,{13,14});assert(!LowerManualInterpolationWithGeometry(vs,bad,4,limits,out,error));
 assert(error=="barycentric-geometry-flat-provoking-vertex");
 bad=ps;bad.pop_back();assert(!LowerManualInterpolationWithGeometry(vs,bad,4,limits,out,error));
 bad=ps;Emit(bad,71,{13,30,31});assert(!LowerManualInterpolationWithGeometry(vs,bad,4,limits,out,error));
 bad=vs;Emit(bad,72,{4,1,11,3});assert(!LowerManualInterpolationWithGeometry(bad,ps,4,limits,out,error));
 // Pure instruction evaluation: different raw packed bit patterns at all three
 // vertices must survive unchanged at EVERY emitted vertex, including NaN bits.
 for(unsigned split=0;split<2;++split) {
 if(split)assert(SplitManualInterpolationInterface(out));
 Module module;assert(module.Parse(out.geometry,3));
 std::map<uint32_t,Words> values,memory;
 struct Pointer{uint32_t var,offset;};std::map<uint32_t,Pointer> pointers;
 std::vector<std::map<uint32_t,Words>> emitted;
 std::map<uint32_t,uint32_t> output_locations;uint32_t position=0;
 for(auto var:module.variables) {
  const auto& n=module.Get(var);const auto type=module.Pointee(n);
  memory[var]=Words(12,0);pointers[var]={var,0};
  if(n.storage==1) for(unsigned k=0;k<12;++k)
   memory[var][k]=(n.location==UINT32_MAX?0x3f000000u:n.location==0?0x7fc01234u:0xff123456u)+k;
  if(n.storage==3) {
   if(n.location==UINT32_MAX)position=var;
   else output_locations[n.location]=var;
  }
 }
 bool body=false;
 for(const auto& w:module.instructions) {
  auto op=w[0]&0xffff;
  if(op==43)values[w[2]]={w[3]};
  if(op==44){auto& v=values[w[2]];for(unsigned i=3;i<w.size();++i)v.push_back(values.at(w[i])[0]);}
  if(op==54)body=true;
  if(!body)continue;
  if(op==65) {
   auto ptr=pointers.at(w[3]);for(unsigned i=4;i<w.size();++i)ptr.offset+=values.at(w[i])[0]*4;
   pointers[w[2]]=ptr;
  }else if(op==83) {
   pointers[w[2]]=pointers.at(w[3]);
  }else if(op==61) {
   auto p=pointers.at(w[3]);const auto& m=memory.at(p.var);
   values[w[2]]=Words(m.begin()+p.offset,m.begin()+p.offset+4);
  }else if(op==62) {
   auto p=pointers.at(w[1]);const auto& v=values.at(w[2]);
   std::copy(v.begin(),v.end(),memory.at(p.var).begin()+p.offset);
  }else if(op==218) {
   emitted.push_back(memory);
   for(auto var:module.variables)if(module.Get(var).storage==3)std::fill(memory[var].begin(),memory[var].end(),0xdeadbeefu);
  }else assert(op==54 || op==248 || op==219 || op==253 || op==56);
 }
 assert(emitted.size()==3);
 for(unsigned vertex=0;vertex<3;++vertex) {
  for(unsigned k=0;k<12;++k)
   assert(emitted[vertex].at(output_locations.at(split?k/4:0))[split?k%4:k]==0x7fc01234u+k);
  for(unsigned k=0;k<4;++k) {
   assert(emitted[vertex].at(position)[k]==0x3f000000u+vertex*4+k);
   assert(emitted[vertex].at(output_locations.at(5))[k]==0xff123456u+vertex*4+k);
  }
  for(auto loc:{3u,4u})for(unsigned k=0;k<3;++k)
   assert(emitted[vertex].at(output_locations.at(loc))[k]==(k==vertex?0x3f800000u:0u));
 }
 for(std::size_t at=5;at<out.pixel.size();at+=out.pixel[at]>>16) {
  auto op=out.pixel[at]&0xffff;
  assert(!(op==17 && out.pixel[at+1]==5284));
  assert(!(op==71 && out.pixel[at+2]==5285));
 }
 }
 // Unsupported whole-array loads/dynamic indices retain the entire old pair,
 // never a split GS combined with an unsplit FS.
 for(auto opcode:{61u,65u}) {
  assert(LowerManualInterpolationWithGeometry(vs,ps,3,limits,out,error));
  Emit(out.pixel,54,{1,91,0,1});
  if(opcode==61)Emit(out.pixel,61,{5,92,7});
  else Emit(out.pixel,65,{12,92,7,93});
  auto before=out;
  assert(!SplitManualInterpolationInterface(out));
  assert(out.pixel==before.pixel && out.geometry==before.geometry);
 }
}
''')

    def test_geometry_capability_requires_all_facts(self):
        source=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_capability_profile.h').read_text()
        self.execute('#include <cassert>\n'+execution.block(source,'constexpr bool GeometryBarycentricBridgeAvailable(')+r'''
int main(){for(unsigned b=0;b<16;++b)
 assert(GeometryBarycentricBridgeAvailable(b&1,b&2,b&4,b&8)==(b==15));}
''')


if __name__=='__main__':unittest.main()
