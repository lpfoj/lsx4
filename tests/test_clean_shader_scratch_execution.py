"""Capacity reuse must preserve exact payloads and empty moved-from scratch semantics."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_pthread_cond_deadline_execution import compiler_command
from tests.test_shader_permutation_info_ownership_contract import cpp_function

ROOT = Path(__file__).resolve().parents[1]


class CleanShaderScratch(unittest.TestCase):
    def test_production_activation_and_refresh(self):
        header = (ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_pipeline_cache.h').read_text()
        info = (ROOT/'funnel-arm/src/shader_recompiler/info.h').read_text()
        activate = cpp_function(header, 'Shader::Info& ActivatePermut(')
        refresh = cpp_function(info, 'void RefreshFlatBuf(')
        code = r'''
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <memory>
#include <span>
#include <vector>
using u32=std::uint32_t; using u64=std::uint64_t;
#define ASSERT assert
namespace Shader {
constexpr unsigned NUM_USER_DATA_REGS=16;
using SrtMemoryRanges=std::vector<int>;
using PFN_SrtMemoryRead=bool(*)(u64,void*,u64);
struct Srt {
 unsigned flattened_bufsize_dw=32;
 void(*walker_func)(const u32*,u32*)=nullptr;
 std::vector<int> portable_nodes;
};
void RunPortableSrtWalker(const u32*,u32*,const Srt&,u32,u64,SrtMemoryRanges*,PFN_SrtMemoryRead) {}
struct ShaderParams { std::span<const u32> user_data; u64 Base() const { return 42; } };
struct Info {
 u64 pgm_base=0,pgm_hash=1; unsigned stage=0;
 Srt srt_info;
 std::span<const u32> user_data;
 std::shared_ptr<const std::vector<u32>> flattened_ud_lease;
 std::vector<u32> flattened_ud_buf;
 REFRESH
};
}
struct Program {
 struct Module { std::unique_ptr<Shader::Info> info=std::make_unique<Shader::Info>(); };
 std::vector<Module> modules{2};
 Shader::Info info;
 ACTIVATE
};
int main() {
 const std::vector<u32> full(16,77),short_ud{11,12};
 Shader::ShaderParams params{short_ud};
 // Demonstrate why merely swapping capacity is insufficient: stale prefix
 // registers survive RefreshFlatBuf when the next user-data span is shorter.
 { Program p; p.info.flattened_ud_buf.assign(32,1);
   p.modules[0].info->flattened_ud_buf.assign(32,99);
   p.ActivatePermut(0,params,true,false);
   p.info.user_data=short_ud; p.info.RefreshFlatBuf();
   assert(p.info.flattened_ud_buf[2]==99); // historical path, not newly enabled
 }
 for(bool clean : {false,true}) {
   Program p;
   p.modules[1].info->flattened_ud_buf={333};
   for(unsigned iteration=0;iteration<100;++iteration) {
     p.info.user_data=(iteration%2)?std::span<const u32>(short_ud):std::span<const u32>(full);
     p.info.srt_info.flattened_bufsize_dw=iteration%3?32:48;
     p.info.RefreshFlatBuf();
     const auto expected=p.info.flattened_ud_buf;
     const auto* storage=p.info.flattened_ud_buf.data();
     p.modules[0].info->flattened_ud_lease=std::make_shared<const std::vector<u32>>(1,123);
     auto& selected=p.ActivatePermut(0,params,clean,clean);
     assert(selected.flattened_ud_buf==expected && selected.flattened_ud_buf.data()==storage);
     assert(selected.pgm_base==42 && selected.user_data.data()==short_ud.data());
     assert(!selected.flattened_ud_lease && p.info.flattened_ud_buf.empty());
     assert(p.modules[1].info->flattened_ud_buf==std::vector<u32>{333});
     if(iteration%2) {
       assert(selected.flattened_ud_buf[0]==11 && selected.flattened_ud_buf[1]==12);
       for(unsigned n=2;n<16;++n) assert(selected.flattened_ud_buf[n]==0);
     }
     if(clean && iteration>2) assert(p.info.flattened_ud_buf.capacity()>=32);
   }
 }
}
'''.replace('REFRESH', refresh).replace('ACTIVATE', activate)
        with tempfile.TemporaryDirectory(prefix='lsx4-clean-scratch-') as tmp:
            d=Path(tmp);src=d/'test.cpp';exe=d/('test.exe' if os.name=='nt' else 'test')
            src.write_text(code)
            cmd,env,msvc=compiler_command()
            args=([str(src),'/Fe:'+str(exe),'/Fo:'+str(d/'test.obj')]
                  if msvc else [str(src),'-o',str(exe)])
            r=subprocess.run(cmd+args,cwd=d,env=env,capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stdout+r.stderr)
            subprocess.run([str(exe)],check=True,timeout=10)

    def test_new_route_is_explicit_not_an_automatic_driver_default(self):
        source=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_pipeline_cache.cpp').read_text()
        gate=cpp_function(source,'bool ExecutorProgramCleanScratchRecycleEnabled()')
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled(',gate)
        self.assertIn('!defined(LSX4_PS5_DESKTOP_PATH)',gate)
        self.assertNotIn('DefaultEnabled',gate)
        self.assertNotIn('CUSA',gate)
        body=cpp_function(source,'PipelineCache::GetProgram(')
        self.assertEqual(body.count('clean_recycled_scratch);'),4)


if __name__=='__main__':unittest.main()
