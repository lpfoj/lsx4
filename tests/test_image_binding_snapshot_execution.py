"""Reuse the same normalized image descriptor, never a cross-draw guest cache."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.test_pthread_cond_deadline_execution import compiler_command
from tests.test_shader_permutation_info_ownership_contract import cpp_function

ROOT = Path(__file__).resolve().parents[1]


class ImageBindingSnapshot(unittest.TestCase):
    def test_production_binding_count_matches_original_for_all_mip_fields(self):
        text = (ROOT/'funnel-arm/src/shader_recompiler/resource.h').read_text()
        snapshot = cpp_function(text, 'u32 NumBindingsFromSharp(')
        original_route = cpp_function(text, 'u32 NumBindings(const auto& info)')
        code = r'''
#include <cassert>
#include <cstdint>
using u32=std::uint32_t;
namespace AmdGpu { struct Image { u32 last_level,base_level; }; }
enum class MipStorageFallbackMode : u32 { None, DynamicIndex, ConstantIndex };
struct Info { AmdGpu::Image normalized; mutable unsigned reads=0; };
struct Resource {
 MipStorageFallbackMode mip_fallback_mode;
 AmdGpu::Image GetSharp(const Info& info) const { ++info.reads; return info.normalized; }
 SNAPSHOT
 ORIGINAL
};
int main() {
 // Include reversed ranges: preserve historical unsigned arithmetic exactly,
 // rather than silently changing invalid-descriptor handling in this optimization.
 for(auto mode:{MipStorageFallbackMode::None,MipStorageFallbackMode::DynamicIndex,
                MipStorageFallbackMode::ConstantIndex}) {
  Resource r{mode};
  for(u32 base=0;base<16;++base) for(u32 last=0;last<16;++last) {
   Info info{{last,base}};
   const auto sharp=r.GetSharp(info);
   const u32 expected=mode==MipStorageFallbackMode::DynamicIndex ? last-base+1 : 1;
   assert(r.NumBindingsFromSharp(sharp)==expected && info.reads==1);
   assert(r.NumBindings(info)==expected && info.reads==2);
   // A later descriptor gets a new read, not reuse of a previous draw's value.
   info.normalized={15,0};
   assert(r.NumBindings(info)==(mode==MipStorageFallbackMode::DynamicIndex?16u:1u));
   assert(info.reads==3);
  }
 }
}
'''.replace('SNAPSHOT', snapshot).replace('ORIGINAL', original_route)
        code = '#include <initializer_list>\n'+code
        with tempfile.TemporaryDirectory(prefix='lsx4-image-binding-') as tmp:
            d=Path(tmp);src=d/'test.cpp';exe=d/('test.exe' if os.name=='nt' else 'test')
            src.write_text(code)
            cmd,env,msvc=compiler_command()
            flags=([str(src),'/Fe:'+str(exe),'/Fo:'+str(d/'test.obj')]
                   if msvc else [str(src),'-o',str(exe)])
            r=subprocess.run(cmd+flags,cwd=d,env=env,capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stdout+r.stderr)
            subprocess.run([str(exe)],check=True,timeout=10)

    def test_only_specialization_reuses_already_normalized_sharp(self):
        spec=(ROOT/'funnel-arm/src/shader_recompiler/specialization.h').read_text()
        self.assertIn('spec.num_bindings = desc.NumBindingsFromSharp(sharp);',spec)
        loop=cpp_function(spec,'void ForEachSharp(u32& binding,')
        self.assertIn('const auto sharp = desc.GetSharp(*info);',loop)
        self.assertIn('func(spec, desc, sharp);',loop)
        resource=(ROOT/'funnel-arm/src/shader_recompiler/resource.h').read_text()
        helper=cpp_function(resource,'u32 NumBindingsFromSharp(')
        for forbidden in ('static ', 'GetSharp(', 'ReadUdSharp', 'CUSA', 'cache'):
            self.assertNotIn(forbidden,helper)


if __name__=='__main__':
    unittest.main()
