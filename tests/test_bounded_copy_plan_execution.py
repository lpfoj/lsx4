"""Byte oracle for the recognized bounded64 shader, including refused shapes."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]


class BoundedCopyTests(unittest.TestCase):
    def test_actual_planner_matches_lane_execution(self):
        header = ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_bounded_copy_plan.h'
        code = r'''
#include <array>
#include <iostream>
#include <random>
#include <stdexcept>
#include "HEADER"
using namespace Vulkan::BoundedCopy;
void check(bool b){if(!b)throw std::runtime_error("bounded copy contract");}
int main(){
 std::mt19937 rng(0x13a3dcd9);
 std::array<std::uint32_t,2048> source, oracle, result;
 for(auto& x:source)x=rng();
 for(int trial=0;trial<10000;++trial){
  std::vector<Control> controls;
  for(unsigned g=0;g<16;++g) controls.push_back({g*128, rng()%1980, rng()%100});
  const unsigned limit=rng()%2049;
  auto plan=Plan(controls,0x10000,8192,0x20000,8192,limit);check(plan.has_value());
  oracle.fill(0xa5a5a5a5);result=oracle;
  for(auto c:controls) for(unsigned lane=0;lane<64;++lane)
   if(lane<=c.end_inclusive && c.destination+lane<limit)
    oracle[c.destination+lane]=source[c.source+lane];
  for(auto r:*plan)for(unsigned i=0;i<r.size/4;++i)
    result[r.destination/4+i]=source[r.source/4+i];
  check(oracle==result);
 }
 auto run=[](std::vector<Control> c, std::uint64_t sb=0x10000,
             std::uint64_t db=0x20000,unsigned limit=2048){
  return Plan(c,sb,8192,db,8192,limit);
 };
 auto p=run({{0,0,0}});check(p && p->size()==1 && (*p)[0].size==4);
 p=run({{0,0,0xffffffff}});check(p && (*p)[0].size==256);
 p=run({{0,0,63},{64,64,63}});check(p && p->size()==1 && (*p)[0].size==512);
 p=run({{10,0,63}},0x10000,0x20000,12);check(p && (*p)[0].size==8);
 p=run({{10,0,63}},0x10000,0x20000,10);check(p && p->empty());
 check(!run({{0,2047,1}})); // A masked destination does not legalize source OOB.
 check(!run({{10,2047,63}},0x10000,0x20000,0));
 check(!run({{2047,0,1}},0x10000,0x20000,4096));
 check(!run({{0,0xffffffff,1}}));
 check(!run({{0xffffffff,0,1}}));
 check(!run({{0,0,63}},0x10000,0x10000));
 check(!run({{0,0,63},{1,128,63}})); // overlapping destinations
 check(!run({{128,0,63},{256,128,63}},0x10000,0x10000)); // cross-region RAW
 check(!run({{0,0,1}},~0ULL-10));
 check(!run(std::vector<Control>(65537)));
 check(run({}).has_value());
 std::cout<<"PASS 10000 byte-oracle cases and boundaries/overlap/overflow\n";
}
'''.replace('HEADER', header.as_posix())
        with tempfile.TemporaryDirectory(prefix='lsx4-bounded-copy-') as temp:
            directory = Path(temp)
            source = directory / 'test.cpp'
            binary = directory / ('test.exe' if os.name == 'nt' else 'test')
            source.write_text(code)
            command, env, msvc = compiler_command()
            command += ([str(source), '/Fe:' + str(binary), '/Fo:' + str(directory / 'test.obj')]
                        if msvc else [str(source), '-o', str(binary)])
            built = subprocess.run(command, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=20)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            print(run.stdout.strip())

    def test_opt_in_keeps_old_kernel_and_safe_gpu_path(self):
        from tests.test_gpu_idle_completion_publication_execution import body
        source = (ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_shader_hle.cpp').read_text()
        impl = body(source, 'static bool ExecuteBoundedCopyShaderHLE(')
        for required in ('TitleScopedOptimizationMarkerEnabled', 'current != Program',
                         'IsMemoryGpuModified', 'TryCopyReadableMemory', 'ValidateSnapshotAccess',
                         'SiblingAliasRanges().empty()', 'GetRegisteredBufferForBinding',
                         'QueueBufferCopies', 'batch.Flush()'):
            self.assertIn(required, impl)
        for forbidden in ('memmove(', 'memcpy(reinterpret_cast', 'scheduler.Finish(',
                          'copyBuffer(', 'is_written = false'):
            self.assertNotIn(forbidden, impl)
        self.assertIn('case COPY_SHADER_HASH:\n        return ExecuteCopyShaderHLE', source)


if __name__ == '__main__':
    unittest.main()
