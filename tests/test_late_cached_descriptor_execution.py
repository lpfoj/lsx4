"""Execute production late resolution against retired and relocated backings."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.test_gpu_idle_completion_publication_execution import body
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_rasterizer.cpp'


class LateDescriptors(unittest.TestCase):
    def test_production_resolution_after_merges(self):
        function = body(SOURCE.read_text(), 'void Rasterizer::FinalizeCachedBufferBindings()')
        code = r'''
#include <algorithm>
#include <array>
#include <vector>
#include <optional>
#include <stdexcept>
#include <iostream>
using u32 = unsigned; using u64 = unsigned long long; using VAddr = u64;
void check(bool b){if(!b)throw std::runtime_error("late descriptor contract");}
namespace Common {template<class T> T AlignDown(T v,T a){return v & ~(a-1);}}
namespace vk {
using AccessFlags2 = unsigned;
enum class PipelineStageFlagBits2{eAllCommands};
struct DescriptorBufferInfo {u64 buffer,offset,range;};
struct Barrier {u64 buffer;unsigned access;};
}
struct Buffer {
 u64 base, handle; unsigned accesses = 0;
 u64 Offset(u64 a){check(a>=base);return a-base;}
 u64 Handle(){return handle;}
 std::optional<vk::Barrier> GetBarrier(unsigned a,vk::PipelineStageFlagBits2){
  accesses |= a;return vk::Barrier{handle,a};
 }
};
namespace VideoCore {using Buffer=::Buffer;}
namespace Shader {constexpr u32 NUM_BUFFERS=40;}
struct Cache {
 Buffer current{0x10000, 222};unsigned lookups=0;
 Buffer other{0x100000,555};
 Buffer& GetRegisteredBufferForBinding(u64 address,u32 size){
  check(address>=current.base && size>0);++lookups;
  return address>=other.base?other:current;
 }
};
struct Push {unsigned offsets[8]{};void AddOffset(unsigned i,unsigned v){offsets[i]=v;}};
struct Rasterizer {
 struct CachedBufferBinding {u64 address;u32 size,descriptor_index,push_binding,alignment;unsigned access;};
 std::vector<CachedBufferBinding> cached_buffer_bindings;
 Cache buffer_cache; Push push_data;
 std::vector<vk::DescriptorBufferInfo> buffer_infos;
 std::vector<vk::Barrier> buffer_barriers;
 void FinalizeCachedBufferBindings();
};
''' + function + r'''
int main(){
 Rasterizer r;
 // Old SSBO111 has been destroyed; both aliases now belong to222.
 // A snapshot and a null binding must remain untouched.
 r.buffer_infos={{111,0,160000},{111,160000,6553600},{333,96,32},{0,0,~0ULL}};
 r.cached_buffer_bindings={{0x22f04,160000,0,0,64,1},{0x4a004,6553600,1,1,64,3}};
 r.FinalizeCachedBufferBindings();
 check(r.buffer_infos[0].buffer==222 && r.buffer_infos[0].offset==0x12f00);
 check(r.buffer_infos[0].range==160004 && r.push_data.offsets[0]==4);
 check(r.buffer_infos[1].buffer==222 && r.buffer_infos[1].offset==0x3a000);
 check(r.buffer_infos[1].range==6553604 && r.push_data.offsets[1]==4);
 check(r.buffer_infos[2].buffer==333 && r.buffer_infos[2].offset==96);
 check(r.buffer_infos[3].buffer==0);
 check(r.buffer_barriers.size()==1 && r.buffer_barriers[0].buffer==222);
 check(r.buffer_barriers[0].access==3 && r.buffer_cache.lookups==2);
 // Another merge changes the base again, with no old-slot dereference.
 r.buffer_cache.current={0x8000,444};r.buffer_barriers.clear();
 r.FinalizeCachedBufferBindings();
 check(r.buffer_infos[0].buffer==444 && r.buffer_infos[0].offset==0x1af00);
 // Padding the largest legal u32 range must not overflow in u32 arithmetic.
 r.cached_buffer_bindings={{0x22f04,0xffffffff,0,0,64,1}};
 r.FinalizeCachedBufferBindings();check(r.buffer_infos[0].range==0x100000003ULL);
 // Distinct canonical buffers retain independent masks and barriers.
 Rasterizer distinct;distinct.buffer_infos.resize(3);
 distinct.cached_buffer_bindings={{0x10000,16,0,0,64,1},
                                  {0x100000,16,1,1,64,4},
                                  {0x10008,16,2,2,64,2}};
 distinct.FinalizeCachedBufferBindings();check(distinct.buffer_barriers.size()==2);
 check(distinct.buffer_barriers[0].buffer==222 && distinct.buffer_barriers[0].access==3);
 check(distinct.buffer_barriers[1].buffer==555 && distinct.buffer_barriers[1].access==4);
 std::cout<<"PASS late authoritative handles, aliases, barriers, snapshots, range overflow\n";
}
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-late-descriptor-') as temp:
            directory = Path(temp)
            source = directory / 'test.cpp'
            binary = directory / ('test.exe' if os.name == 'nt' else 'test')
            source.write_text(code)
            command, env, msvc = compiler_command()
            command += ([str(source), '/Fe:' + str(binary), '/Fo:' + str(directory / 'test.obj')]
                        if msvc else [str(source), '-o', str(binary)])
            built = subprocess.run(command, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=15)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            print(run.stdout.strip())

    def test_all_emit_sites_finalize_and_lookup_cannot_advance_tick(self):
        source = SOURCE.read_text()



        trace_start = source.find('    static const bool character_descriptor_trace =')
        if trace_start >= 0:
            guard_start = source.rfind('#if defined(__ANDROID__)', 0, trace_start)
            trace_end = source.index('#endif', trace_start) + len('#endif\n')
            source = source[:guard_start] + source[trace_end:]
        emission = 'pipeline->BindResources(set_writes, buffer_barriers, push_data);'
        self.assertEqual(source.count(emission), 4)
        self.assertEqual(source.count('FinalizeCachedBufferBindings();\n    ' + emission), 4)
        cache = (ROOT / 'funnel-arm/src/video_core/buffer_cache/buffer_cache.cpp').read_text()
        lookup = body(cache, 'Buffer& BufferCache::GetRegisteredBufferForBinding(')
        for forbidden in ('FindBuffer(', 'CreateBuffer(', 'scheduler.', 'ObtainBuffer(', 'Synchronize'):
            self.assertNotIn(forbidden, lookup)
        self.assertIn('!buffer.is_deleted && buffer.IsInBounds(address, size)', lookup)
        bind = body(source, 'void Rasterizer::BindBuffers(')
        self.assertIn('cache_backed = vk_buffer != &buffer_cache.GetBuffer(VideoCore::NULL_BUFFER_ID)', bind)
        self.assertIn('if (cache_backed) {', bind)

    def test_writable_alias_remains_visible_to_next_command(self):


        import sys
        with tempfile.TemporaryDirectory(prefix='lsx4-alias-access-') as temp:
            run = subprocess.run([
                sys.executable, '-B', str(ROOT/'tools/audit_cached_binding_hazards.py'),
                '--out', str(Path(temp)/'audit')], cwd=ROOT,
                capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stdout+run.stderr)
            self.assertIn('alias_accounting=SAFE exactGameCause=0', run.stdout)


if __name__ == '__main__':
    unittest.main()
