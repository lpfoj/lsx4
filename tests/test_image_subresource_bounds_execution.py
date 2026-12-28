"""Execute production subresource bounds and retain conservative synchronization."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]

class ImageSubresourceBoundsTests(unittest.TestCase):
    def test_production_bounds(self):
        types = (ROOT/'funnel-arm/src/video_core/texture_cache/types.h').read_text()
        structs = types.split('struct SubresourceBase {',1)[1].split('struct ImageCopy {',1)[0]
        source = '#include <cstdint>\n#include <compare>\nusing u32=std::uint32_t;\nstruct SubresourceBase {' + structs + r'''
int main() {
    SubresourceRange r{};
    if (!r.FitsWithin({1,1})) return 1;
    r={{2,3},{2,4}};
    if (!r.FitsWithin({4,7}) || r.FitsWithin({3,7}) || r.FitsWithin({4,6})) return 2;
    r={{0,4137},{1,1}};
    if (r.FitsWithin({5,1})) return 3;
    r={{0xffffffffu,0},{2,1}};
    if (r.FitsWithin({8,1})) return 4;
    r={{0,0xffffffffu},{1,2}};
    if (r.FitsWithin({1,8})) return 5;
    r={{0,0},{0,1}};
    if (r.FitsWithin({1,1})) return 6;
    r={{0,0},{1,0}};
    if (r.FitsWithin({1,1})) return 7;
    for (u32 ml=1;ml<8;++ml) for (u32 al=1;al<12;++al)
      for (u32 m=0;m<=ml;++m) for (u32 a=0;a<=al;++a) {
        r={{m,a},{1,1}};
        if (r.FitsWithin({ml,al}) != (m<ml && a<al)) return 8;
      }
}
'''
        command, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-subresource-') as tmp:
            cpp=Path(tmp)/'bounds.cpp'; binary=Path(tmp)/('bounds.exe' if os.name=='nt' else 'bounds')
            cpp.write_text(source)
            flags=[str(cpp),f'/Fe:{binary}'] if msvc else [str(cpp),'-o',str(binary)]
            build=subprocess.run(command+flags,cwd=tmp,env=env,capture_output=True,text=True,timeout=60)
            self.assertEqual(build.returncode,0,build.stdout+build.stderr)
            run=subprocess.run([str(binary)],capture_output=True,timeout=10)
            self.assertEqual(run.returncode,0)

    def test_invalid_barrier_is_full_transition_not_skipped(self):
        image=(ROOT/'funnel-arm/src/video_core/texture_cache/image.cpp').read_text()
        guard=image.split('if (subres_range && !subres_range->FitsWithin(info.resources))',1)[1].split('const bool needs_partial_transition',1)[0]
        self.assertIn('subres_range.reset();',guard)
        self.assertNotIn('return',guard)
        cache=(ROOT/'funnel-arm/src/video_core/texture_cache/texture_cache.cpp').read_text()
        find=cache.split('ImageView* TextureCache::FindTexture(',1)[1].split('ImageView* TextureCache::FindRenderTarget',1)[0]
        self.assertLess(find.index('FitsWithin(view_resources)'),find.index('image.FindView(view_info)'))
        self.assertIn('view_info.range = {};',find)

if __name__=='__main__': unittest.main()
