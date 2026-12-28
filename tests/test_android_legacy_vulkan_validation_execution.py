"""Execute the production choices behind physical TECNO VVL regressions."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from test_exact_snapshot_retry_execution import ExactSnapshotRetry, block

ROOT = Path(__file__).resolve().parents[1]
VK = ROOT / 'funnel-arm/src/video_core/renderer_vulkan'
SPV = ROOT / 'funnel-arm/src/shader_recompiler/backend/spirv'
SHADERS = ROOT / 'funnel-arm/src/video_core/host_shaders'
SHADER_TOOLS = Path('C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/29.0.14206865/shader-tools/windows-x86_64')


class LegacyValidation(unittest.TestCase):
    execute = ExactSnapshotRetry.execute

    def test_actual_depth_layout_and_pool_choices(self):
        header = (VK / 'vk_instance.h').read_text()
        functions = '\n'.join(block(header, signature) for signature in (
            '    bool IsSeparateDepthStencilLayoutsSupported() const',
            '    vk::ImageLayout DepthAttachmentLayout(',
            '    vk::ImageLayout DepthReadOnlyLayout('))
        instance = (VK / 'vk_instance.cpp').read_text()
        start = instance.index('    capability_profile.descriptor_update_after_bind_pool =')
        end = instance.index('    capability_profile.api_version', start)
        feature_selection = instance[start:end]
        pool = (VK / 'vk_resource_pool.cpp').read_text()
        pool_selection = pool[pool.index('pool_flags{') + len('pool_flags{'):]
        pool_selection = pool_selection[:pool_selection.index('},')]
        self.execute(r'''
#include <cassert>
#include <cstdint>
#include <initializer_list>
namespace vk {
enum class ImageLayout { eDepthAttachmentOptimal,eDepthStencilAttachmentOptimal,
 eDepthReadOnlyOptimal,eDepthStencilReadOnlyOptimal };
using DescriptorPoolCreateFlags=unsigned;
namespace DescriptorPoolCreateFlagBits { constexpr unsigned eUpdateAfterBind=2; }
}
struct Profile {bool separate_depth_stencil_layouts=false,descriptor_update_after_bind_pool=false;};
struct Instance { Profile capability_profile;
const Profile& GetCapabilityProfile()const{return capability_profile;}
''' + functions + r'''
};
int main(){using L=vk::ImageLayout;
 for(bool promoted_12:{false,true})for(bool supported:{false,true}){
  Profile capability_profile;struct{bool separateDepthStencilLayouts;} vk12_features{supported};
''' + feature_selection + r'''
  Instance instance{capability_profile}; auto flags = ''' + pool_selection + r''';
  assert(flags==(promoted_12?2u:0u));
  assert(instance.IsSeparateDepthStencilLayoutsSupported()==(promoted_12&&supported));
  assert(instance.DepthAttachmentLayout()==(promoted_12&&supported?L::eDepthAttachmentOptimal:L::eDepthStencilAttachmentOptimal));
  assert(instance.DepthReadOnlyLayout()==(promoted_12&&supported?L::eDepthReadOnlyOptimal:L::eDepthStencilReadOnlyOptimal));
  assert(instance.DepthAttachmentLayout(true)==L::eDepthStencilAttachmentOptimal);
  assert(instance.DepthReadOnlyLayout(true)==L::eDepthStencilReadOnlyOptimal);
 }
}
''')
        self.assertEqual(pool.count('.flags = pool_flags,'), 2)
        for file in ('vk_rasterizer.cpp', '../texture_cache/blit_helper.cpp',
                     '../texture_cache/texture_cache.cpp'):
            source = (VK / file).read_text()
            self.assertNotIn('vk::ImageLayout::eDepthAttachmentOptimal', source)
            self.assertIn('instance.DepthAttachmentLayout(', source)

    def test_actual_spirv_interface_admission(self):
        header = (SPV / 'spirv_emit_context.h').read_text()
        function = block(header, '    void AddInterface(')
        self.execute(r'''
#include <cassert>
#include <cstdint>
#include <vector>
#include <initializer_list>
using Id=unsigned;
namespace spv{enum class StorageClass{Input,Output,PushConstant,Uniform,UniformConstant,StorageBuffer,Workgroup};}
struct Context {struct{unsigned supported_spirv;}profile;std::vector<Id>interfaces;
''' + function + r'''
};
int main(){using S=spv::StorageClass;
 for(unsigned v:{0x10000u,0x10300u,0x10400u,0x10500u,0x10600u}){
  Context c{{v}};
  for(auto storage:{S::Input,S::Output,S::PushConstant,S::Uniform,S::UniformConstant,S::StorageBuffer,S::Workgroup}){
   auto before=c.interfaces.size();c.AddInterface(unsigned(storage)+1,storage);
   assert(c.interfaces.size()==before+(v>=0x10400u||storage==S::Input||storage==S::Output));
  }
 }
}
''')
        source = (SPV / 'spirv_emit_context.cpp').read_text()

        self.assertEqual(source.count('interfaces.push_back('), 1)
        self.assertIn('interfaces.push_back(gl_in);', source)
        self.assertIn('AddInterface(push_data_block, spv::StorageClass::PushConstant)', source)
        self.assertIn('AddInterface(variable, spv::StorageClass::Workgroup)', source)
        self.assertEqual(source.count('AddInterface(id, spv::StorageClass::UniformConstant)'), 2)

    def test_actual_fault_address_shader_without_int64(self):
        shader = SHADERS / 'fault_buffer_process.comp'
        source = shader.read_text()
        start = source.index('#if CACHING_PAGEBITS == 0')
        end = source.index('#endif', start) + len('#endif')
        body = source[start:end]
        functions = []
        shifts = (0, 1, 12, 16, 31, 32, 63)
        for bits in shifts:
            functions.append(f'\n#define CACHING_PAGEBITS {bits}\n'
                             f'uvec2 encode{bits}(uint32_t page){{uvec2 download_buffer[1];unsigned store_index=0;\n'
                             + body + '\nreturn download_buffer[0];}\n#undef CACHING_PAGEBITS\n')
        checks = ''.join(f'check({bits},encode{bits});' for bits in shifts)
        self.execute(r'''
#include <cassert>
#include <cstdint>
#include <initializer_list>
struct uvec2{uint32_t x,y;};
''' + '\n'.join(functions) + r'''
void check(unsigned shift,uvec2(*encode)(uint32_t)){
 uint32_t p=0x12345678;
 for(unsigned i=0;i<10000;++i){p=p*1664525+1013904223;auto a=encode(p);
  assert((uint64_t(a.x)|(uint64_t(a.y)<<32))==(uint64_t(p)<<shift));}
 for(uint32_t page:{0u,1u,0x80000000u,~0u}){auto a=encode(page);
  assert((uint64_t(a.x)|(uint64_t(a.y)<<32))==(uint64_t(page)<<shift));}
}
int main(){''' + checks + '}')
        with tempfile.TemporaryDirectory(prefix='lsx4-fault-shader-') as temporary:
            out = Path(temporary) / 'fault.spv'
            for bits in shifts:
                command = [str(SHADER_TOOLS / 'glslc.exe'), '--target-env=vulkan1.1',
                           '-fshader-stage=compute', f'-DCACHING_PAGEBITS={bits}',
                           '-DMAX_PAGE_FAULTS=1024', '-DFAULT_WORDS=64', str(shader), '-o', str(out)]
                result = subprocess.run(command, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                result = subprocess.run([str(SHADER_TOOLS / 'spirv-val.exe'), '--target-env',
                                         'vulkan1.1', str(out)], capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                dis = subprocess.check_output([str(SHADER_TOOLS / 'spirv-dis.exe'), str(out)], text=True)
                self.assertNotIn('OpCapability Int64', dis)
                self.assertRegex(dis, r'OpDecorate %\S+ ArrayStride 8\b')

    def test_optional_tool_query_requires_negotiated_core(self):
        source = (VK / 'vk_instance.cpp').read_text()
        body = block(source, 'void Instance::CollectToolingInfo() const')
        gate = 'std::min(properties.apiVersion, TargetVulkanApiVersion) < VK_API_VERSION_1_3'
        self.assertIn(gate, body)
        self.assertLess(body.index(gate), body.index('physical_device.getToolProperties()'))

    def test_unconditional_discard_closes_legacy_block_before_syntax_edge(self):
        source = (SPV / 'emit_spirv_special.cpp').read_text()
        function = block(source, 'void EmitDiscard(EmitContext& ctx)')
        self.execute(r'''
#include <cassert>
#include <initializer_list>
struct EmitContext {
 struct{unsigned supported_spirv;}profile;
 bool terminated=false;unsigned kills=0,demotes=0,labels=0,branches=0;
 void OpKill(){assert(!terminated);terminated=true;++kills;}
 void OpDemoteToHelperInvocationEXT(){assert(!terminated);++demotes;}
 void AddLabel(){assert(terminated);terminated=false;++labels;}
 void OpBranch(){assert(!terminated);terminated=true;++branches;}
};
''' + function + r'''
int main(){for(unsigned version:{0x10300u,0x10400u,0x10500u,0x10600u}){
 EmitContext c{{version}};EmitDiscard(c);
 assert(c.kills==(version<0x10600u));assert(c.labels==c.kills);
 assert(c.demotes==(version>=0x10600u));
 c.OpBranch();assert(c.branches==1);
}}
''')
        assembly = '''OpCapability Shader
OpMemoryModel Logical GLSL450
OpEntryPoint Fragment %main "main"
OpExecutionMode %main OriginUpperLeft
%void = OpTypeVoid
%fn = OpTypeFunction %void
%main = OpFunction %void None %fn
%entry = OpLabel
OpKill
{continuation}
OpBranch %merge
%merge = OpLabel
OpReturn
OpFunctionEnd
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-kill-block-') as temporary:
            directory = Path(temporary)
            for fixed in (False, True):
                asm = directory / ('fixed.spvasm' if fixed else 'old.spvasm')
                module = asm.with_suffix('.spv')
                asm.write_text(assembly.format(continuation='%unreachable = OpLabel' if fixed else ''))
                result = subprocess.run([str(SHADER_TOOLS / 'spirv-as.exe'), '--target-env',
                                         'vulkan1.1', str(asm), '-o', str(module)],
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                result = subprocess.run([str(SHADER_TOOLS / 'spirv-val.exe'), '--target-env',
                                         'vulkan1.1', str(module)], capture_output=True, text=True, timeout=30)
                if fixed:
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn('Branch must appear in a block', result.stderr)

    def test_secondary_invalidates_all_binding_owners_and_replays_dynamic_once(self):
        header = (VK / 'vk_scheduler.h').read_text()
        invalidate = block(header, '    void InvalidatePrimaryStateAfterSecondary()')
        replay = block(header, '    void ReplayPrimaryDynamicStateAfterSecondary(')
        self.execute(r'''
#include <cassert>
#include <initializer_list>
namespace vk {enum class PipelineBindPoint{eGraphics,eCompute};using CommandBuffer=int;}
struct Dynamic {
 int value=74,emitted=0;unsigned epoch=0,commits=0;bool dirty=false;
 void Invalidate(){dirty=true;++epoch;}
 void Commit(int,const vk::CommandBuffer&){assert(dirty);emitted=value;dirty=false;++commits;}
};
struct Scheduler {
 Dynamic dynamic_state;bool primary_dynamic_replay_pending=false;int instance=0;
 unsigned p[2]{},d[2]{},c[2]{},v=0,b=0,i=0;
 void MarkPipelineBind(vk::PipelineBindPoint x){++p[int(x)];}
 void MarkDescriptorBind(vk::PipelineBindPoint x){++d[int(x)];}
 void MarkPushConstants(vk::PipelineBindPoint x){++c[int(x)];}
 void MarkVertexInput(){++v;}void MarkVertexBufferBind(){++b;}void MarkIndexBufferBind(){++i;}
''' + invalidate + replay + r'''
};
int main(){Scheduler s;
 s.ReplayPrimaryDynamicStateAfterSecondary(1);assert(s.dynamic_state.commits==0);
 for(unsigned n=1;n<=4;++n){
  s.InvalidatePrimaryStateAfterSecondary();assert(s.dynamic_state.value==74);
  for(unsigned j=0;j<2;++j)assert(s.p[j]==n&&s.d[j]==n&&s.c[j]==n);
  assert(s.v==n&&s.b==n&&s.i==n&&s.dynamic_state.epoch==n);
 }
 assert(s.primary_dynamic_replay_pending);
 s.ReplayPrimaryDynamicStateAfterSecondary(1);
 assert(!s.primary_dynamic_replay_pending&&s.dynamic_state.emitted==74&&s.dynamic_state.commits==1);
 s.ReplayPrimaryDynamicStateAfterSecondary(1);assert(s.dynamic_state.commits==1);
 s.dynamic_state.value=83;s.InvalidatePrimaryStateAfterSecondary();
 s.ReplayPrimaryDynamicStateAfterSecondary(1);assert(s.dynamic_state.emitted==83&&s.dynamic_state.commits==2);
}
''')
        tile = (ROOT / 'funnel-arm/src/video_core/texture_cache/tile_manager.cpp').read_text()
        execute = tile.index('primary_cmdbuf.executeCommands(cmdbuf);')
        self.assertIn('scheduler.InvalidatePrimaryStateAfterSecondary();', tile[execute:execute + 160])
        raster = (VK / 'vk_rasterizer.cpp').read_text()
        bind = block(raster, 'void Rasterizer::ExecutorBindGuestGraphicsPipeline(')
        self.assertIn('scheduler.ReplayPrimaryDynamicStateAfterSecondary(cmdbuf);', bind)
        self.assertEqual(raster.count('ExecutorBindGuestGraphicsPipeline(pipeline, cmdbuf);'), 2)

    def test_repeat_frame_retains_layout_and_original_producer_on_acquire_failure(self):
        source = (VK / 'vk_presenter.cpp').read_text()
        prepare = block(source, 'Frame* Presenter::PrepareLastFrame()')
        header = (VK / 'vk_presenter.h').read_text()
        field = re.search(r'vk::ImageLayout presentation_layout\{[^;]+;', header)[0]
        self.assertNotIn('pipelineBarrier', prepare)
        self.assertNotIn('Flush(', prepare)
        self.assertNotIn('ready_tick =', prepare)
        present = block(source, 'void Presenter::Present(')
        first_consumer = present.index('.oldLayout = frame->presentation_layout')
        self.assertLess(present.index('if (!acquired_swapchain_image)'), first_consumer)
        transitions = re.findall(r'frame->presentation_layout = vk::ImageLayout::(\w+);', present)
        self.assertEqual(transitions, ['eTransferSrcOptimal', 'eShaderReadOnlyOptimal'])
        producers = re.findall(r'frame->presentation_layout = vk::ImageLayout::eGeneral;\s*'
                               r'frame->ready_semaphore =', source)
        self.assertEqual(len(producers), 4)
        self.execute(r'''
#include <cassert>
#include <mutex>
using u32=unsigned;using u64=unsigned long long;
#define ASSERT_MSG(x,...) assert(x)
namespace vk {enum class ImageLayout{eGeneral,eShaderReadOnlyOptimal,eTransferSrcOptimal};
enum class Result{eErrorDeviceLost};}
struct Frame {unsigned id=1,repeat_readers=0;bool in_free_queue=false,recycle_after_repeat=false;
 int present_done=7,ready_semaphore=8,ready_master=9;u64 ready_tick=10;
''' + field + r'''
};
struct Presenter {std::mutex free_mutex;Frame* last_submit_frame=nullptr;
 bool lost=false,wait_ok=true;unsigned released=0,marked=0;
 bool IsDeviceLost(){return lost;}void MarkDeviceLost(vk::Result,const char*){++marked;}
 bool WaitForFence(int fence,const char*){assert(fence==7);return wait_ok;}
 void ReleaseRepeatFrame(Frame*f){assert(f->repeat_readers);--f->repeat_readers;++released;}
 Frame* PrepareLastFrame();};
''' + prepare + r'''
int main(){using L=vk::ImageLayout;Presenter p;Frame f;
 assert(!p.PrepareLastFrame());p.last_submit_frame=&f;
 for(L initial:{L::eGeneral,L::eShaderReadOnlyOptimal,L::eTransferSrcOptimal}){
  f.presentation_layout=initial;
  for(unsigned failed_acquire=0;failed_acquire<100;++failed_acquire){
   auto* repeat=p.PrepareLastFrame();assert(repeat==&f&&f.repeat_readers==1);
   assert(f.presentation_layout==initial&&f.ready_semaphore==8&&f.ready_master==9&&f.ready_tick==10);
   p.ReleaseRepeatFrame(repeat);
  }
 }
 p.wait_ok=false;assert(!p.PrepareLastFrame()&&f.repeat_readers==0);
 p.lost=true;assert(!p.PrepareLastFrame()&&p.marked==1&&f.repeat_readers==0);
}
''')

    def test_real_auxiliary_sirit_modules_validate_on_legacy_and_modern_targets(self):
        from test_clip_cull_distance_execution import PREAMBLE
        from test_ps4_shader_mbcnt_execution import compiler_command
        import os
        shader_root = ROOT / 'funnel-arm/src/shader_recompiler'
        pieces = [PREAMBLE]
        for relative, namespace in (
            ('profile.h', 'namespace Shader {'),
            ('clip_cull_distance.h', 'namespace Shader {'),
            ('backend/spirv/emit_spirv_quad_rect.h', 'namespace Shader::Backend::SPIRV {'),
            ('backend/spirv/emit_spirv_quad_rect.cpp', 'namespace Shader::Backend::SPIRV {')):
            source = (shader_root / relative).read_text()
            pieces.append(source[source.index(namespace):])
        pieces.append(r'''
int main(int argc,char**argv){
 ASSERT(argc==2);using namespace Shader;using namespace Shader::Backend::SPIRV;
 FragmentRuntimeInfo fs;fs.num_inputs=2;fs.inputs[0].param_index=0;fs.inputs[1].param_index=1;
 for(u32 version:{0x10300u,0x10500u})for(auto type:{AuxShaderType::RectListTCS,AuxShaderType::QuadListTCS,AuxShaderType::PassthroughTES}){
  auto words=EmitAuxilaryTessShader(type,fs,{},version);
  std::string name=std::string(argv[1])+"/"+std::to_string(version)+"-"+std::to_string(u32(type))+".spv";
  std::ofstream file(name,std::ios::binary);file.write(reinterpret_cast<const char*>(words.data()),words.size()*4);
  ASSERT(bool(file));
 }
}
''')
        with tempfile.TemporaryDirectory(prefix='lsx4-aux-legacy-') as temporary:
            directory = Path(temporary)
            cpp = directory / 'test.cpp'
            cpp.write_text('\n'.join(pieces), encoding='utf-8')
            compiler, env, msvc = compiler_command()
            if msvc:
                compiler = [part.replace('/std:c++20', '/std:c++latest') for part in compiler]
            sirit = ROOT / 'externals/sirit'
            includes = [sirit / 'include', sirit / 'src', sirit / 'externals/SPIRV-Headers/include']
            sources = list((sirit / 'src').glob('*.cpp')) + list((sirit / 'src/instructions').glob('*.cpp'))
            executable = directory / ('test.exe' if os.name == 'nt' else 'test')
            command = compiler + [('/I' if msvc else '-I') + str(path) for path in includes]
            command += [str(cpp)] + list(map(str, sources))
            command += [f'/Fe:{executable}'] if msvc else ['-o', str(executable)]
            result = subprocess.run(command, cwd=directory, env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            subprocess.run([str(executable), str(directory)], check=True, timeout=30)
            modules = list(directory.glob('*.spv'))
            self.assertEqual(len(modules), 6)
            for module in modules:
                version = int(module.stem.split('-')[0])
                target = 'vulkan1.1' if version == 0x10300 else 'vulkan1.2'
                result = subprocess.run([str(SHADER_TOOLS / 'spirv-val.exe'), '--target-env', target,
                                         str(module)], capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, module.name + result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
