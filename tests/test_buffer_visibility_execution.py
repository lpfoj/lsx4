"""Execute the production buffer state tracker; no device or game-state changes.

The tracker has one access/stage pair for an entire allocation, not per-range
visibility. A read transition must therefore publish writes to all later read
classes before the read/read fast path may elide their dependencies.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.test_gpu_idle_completion_publication_execution import body
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'funnel-arm/src/video_core/buffer_cache/buffer.h'


class BufferVisibility(unittest.TestCase):
    def test_production_write_visibility_and_read_reuse(self):
        function = body(SOURCE.read_text(), 'std::optional<vk::BufferMemoryBarrier2> GetBarrier(')
        code = r'''
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <optional>
#include <stdexcept>
using u32=uint32_t; using u64=uint64_t;
void check(bool ok,const char* why){if(!ok){std::fprintf(stderr,"FAIL: %s\n",why);std::exit(1);}}
#define DEBUG_ASSERT(x) check(x,"range")
namespace vk {
using AccessFlags2=u64; using PipelineStageFlags2=u64;
struct AccessFlagBits2 {
 static constexpr u64 eShaderRead=0x20,eShaderWrite=0x40;
 static constexpr u64 eTransferWrite=0x1000,eMemoryRead=0x8000,eMemoryWrite=0x10000;
};
struct PipelineStageFlagBits2 {static constexpr u64 eAllCommands=0x10000;};
struct BufferMemoryBarrier2 {
 u64 srcStageMask,srcAccessMask,dstStageMask,dstAccessMask,buffer,offset,size;
};
}
struct Buffer {
 bool require_storage_buffer_read_write_barrier=false;
 u64 access_mask=0,stage=0,size_bytes=65536;
 struct {u64 buffer=123;} buffer;
''' + function + r'''
};
int main(){
 constexpr u64 W=0x40,R=0x20,INDEX=2,VERTEX=4,INDIRECT=1,TRANSFER=0x800;
 constexpr u64 COMPUTE_STAGE=0x800,INDEX_STAGE=0x100000000ULL;
 for(bool quirk:{false,true}) {
  for(u64 first_read:{INDEX,VERTEX,INDIRECT,TRANSFER,R}) {
   Buffer b;b.require_storage_buffer_read_write_barrier=quirk;
   b.access_mask=W;b.stage=COMPUTE_STAGE;
   auto first=b.GetBarrier(first_read,INDEX_STAGE,4096);
   check(bool(first),"writer must precede first reader");
   check((first->srcAccessMask&W)!=0,"writer availability lost");
   check((first->dstAccessMask&first_read)!=0,"requested read access lost");
   // The next reader can use another offset and access class. Since the
   // whole-allocation state now says read-only, publication must cover it.
   check((first->dstAccessMask&vk::AccessFlagBits2::eMemoryRead)!=0,
         "first read did not publish writes to subsequent read classes");
   check((first->dstStageMask&vk::PipelineStageFlagBits2::eAllCommands)!=0,
         "first read did not cover subsequent reader stages");
   check(first->offset==0 && first->size==b.size_bytes,
         "partial barrier published whole-allocation state");
   auto second=b.GetBarrier(R,COMPUTE_STAGE,0);
   check(!second,"published read/read transition should remain free");
   check(!b.GetBarrier(R,COMPUTE_STAGE),"identical read should remain free");
   auto next_write=b.GetBarrier(W,COMPUTE_STAGE);
   check(bool(next_write),"read-before-write execution dependency lost");
   check((next_write->srcStageMask&INDEX_STAGE)!=0,
         "earlier reader stage lost before write");
   check((next_write->srcStageMask&COMPUTE_STAGE)!=0,
         "later reader stage lost before write");
   auto repeated=b.GetBarrier(W,COMPUTE_STAGE);
   check(bool(repeated),"same-mask overlapping writes were not ordered");
   check((repeated->srcAccessMask&W) && (repeated->dstAccessMask&W),
         "write-after-write access missing");
  }
  Buffer rw;rw.require_storage_buffer_read_write_barrier=quirk;
  rw.access_mask=R|W;rw.stage=COMPUTE_STAGE;
  check(bool(rw.GetBarrier(R|W,COMPUTE_STAGE)),"read/modify/write dependency lost");
 }
 Buffer reads;reads.access_mask=INDEX;reads.stage=INDEX_STAGE;
 check(!reads.GetBarrier(R,COMPUTE_STAGE),"initial read-only transition regressed");
 std::puts("PASS: five reader classes, two quirk states, prefix visibility, WAW, RAW, WAR, read reuse");
}
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-buffer-visibility-') as temp:
            directory = Path(temp)
            source = directory / 'test.cpp'
            binary = directory / ('test.exe' if os.name == 'nt' else 'test')
            source.write_text(code)
            command, env, msvc = compiler_command()
            command += ([str(source), '/Fe:' + str(binary), '/Fo:' + str(directory / 'test.obj')]
                        if msvc else [str(source), '-o', str(binary)])
            build = subprocess.run(command, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=15)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            print(run.stdout.strip())


if __name__ == '__main__':
    unittest.main()
