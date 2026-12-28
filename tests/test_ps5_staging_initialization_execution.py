"""Checked mixed CPU/GPU staging initialization, including failure before submit."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class StagingInitialization(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_producers_gaps_failure_and_exact_coverage(self):
        header = (ROOT / 'src/executor/ps5_desktop/gen5_staging_initialization.h').as_posix()
        self.execute('#include "' + header + '"\n' + r'''
#include <array>
#include <cassert>
#include <limits>
using namespace Lsx4::Ps5Desktop;
int main() {
 for(bool optimize:{false,true}) for(bool cpu_ok:{false,true}) for(bool gpu_ok:{false,true}) {
  // null images, alignment padding, GPU-only readback and allocation tail are gaps.
  std::array<Gen5CompleteUploadRange,3> spans{{{16,19},{256,128},{512,12}}};
  std::vector<uint8_t> bytes(1024,0xD7), expected(1024,0);
  Gen5StagingInitialization plan;
  assert(!plan.ReadyForTransfer());
  assert(plan.Initialize(bytes,1019,spans,optimize));
  assert(!plan.ReadyForTransfer());
  for(size_t i=0;i<bytes.size();++i) {
   bool planned=false;for(auto r:spans)planned |= i>=r.offset&&i<r.offset+r.bytes;
   assert(bytes[i]==(planned&&optimize?0xD7:0));
  }
  assert(!plan.CompleteCpu(16,18)); // a partial or wrong range is not a producer
  bytes[16]=0x3A; // simulate an admitted read failing after touching one byte
  if(cpu_ok) {
   for(size_t i=16;i<35;++i)bytes[i]=expected[i]=uint8_t(i);
   assert(plan.CompleteCpu(16,19));
   assert(!plan.CompleteCpu(16,19)); // no double completion
  }
  assert(!plan.RecordDetile(256,128,31));
  assert(!plan.RecordDetile(256,127,32));
  assert(!plan.RecordDetile(SIZE_MAX,4,1));
  if(gpu_ok) assert(plan.RecordDetile(256,128,32));
  for(size_t i=512;i<524;++i)bytes[i]=expected[i]=uint8_t(i*17);
  assert(plan.CompleteCpu(512,12));
  assert(plan.ReadyForTransfer()==(cpu_ok&&gpu_ok));
  bool submitted=false;
  if(plan.ReadyForTransfer()) {
   // Exact detile word ownership writes every byte before the transfer barrier.
   for(size_t i=256;i<384;++i)bytes[i]=expected[i]=uint8_t(i*31);
   submitted=true;assert(bytes==expected);
  }
  assert(submitted==(cpu_ok&&gpu_ok));
  auto before=bytes;
  assert(!plan.Initialize(bytes,1019,spans,optimize));assert(bytes==before);
 }
 for(auto spans:std::vector<std::vector<Gen5CompleteUploadRange>>{
     {{0,0}},{{0,12},{8,4}},{{20,4},{0,4}},{{31,2}},{{33,1}},{{0,SIZE_MAX}},{{SIZE_MAX,1}}}) {
  Gen5StagingInitialization plan;std::array<uint8_t,32> bytes;bytes.fill(0xA7);auto before=bytes;
  assert(!plan.Initialize(bytes,32,spans,true));assert(bytes==before);
  assert(!plan.ReadyForTransfer());
 }
 Gen5StagingInitialization invalid;std::array<uint8_t,4> bytes{1,2,3,4};
 assert(!invalid.Initialize(bytes,5,{},true));assert((bytes==std::array<uint8_t,4>{1,2,3,4}));
 Gen5StagingInitialization empty;assert(empty.Initialize(bytes,4,{},true));
 assert(empty.ReadyForTransfer());assert((bytes==std::array<uint8_t,4>{}));
 // Oversized bookkeeping uses zero-first fallback, not a new resource rejection.
 std::vector<Gen5CompleteUploadRange> many;
 for(size_t i=0;i<257;++i)many.push_back({i*8,4});
 std::vector<uint8_t> many_bytes(257*8,0xA7);Gen5StagingInitialization big;
 assert(big.Initialize(many_bytes,many_bytes.size(),many,true));
 for(auto v:many_bytes)assert(v==0);
 for(auto r:many)assert(big.RecordDetile(r.offset,r.bytes,1));
 assert(big.ReadyForTransfer());
}
''')

    def test_actual_production_readiness_precedes_any_consumer(self):
        source = (ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        compute = execution.block(source, 'bool ExecuteVulkanGen5ComputeImages(')
        self.assertIn('compute_gpu_detile ? &compute_staging_initialization : nullptr', compute)
        self.assertIn('if (initial_data != nullptr || !compute_gpu_detile) return false;', compute)


        cpu = compute.rindex('compute_staging_initialization.CompleteCpu(')
        self.assertIn('!null_image && !gpu_uploaded', compute[cpu-110:cpu])
        self.assertLess(compute.index('if (!uploaded) { cleanup(); return false; }'), cpu)
        hit = compute.index('native.retained_hit = true;')
        hit_cpu = compute.index('compute_staging_initialization.CompleteCpu(', hit)
        self.assertLess(compute.index('std::memset(', hit), hit_cpu)
        self.assertIn('continue;', compute[hit_cpu:hit_cpu+190])
        recorded = compute.index('compute_staging_initialization.RecordDetile(')
        self.assertLess(compute.index('vkCmdDispatch(command_buffer,gx,'), recorded)
        ready = compute.index('compute_staging_initialization.ReadyForTransfer()')
        self.assertLess(recorded, ready)
        self.assertIn('VK_ACCESS_SHADER_WRITE_BIT,VK_ACCESS_TRANSFER_READ_BIT', compute[recorded:ready])
        self.assertIn('cleanup();return false;', compute[ready:ready+110])
        self.assertLess(ready, compute.index('vkCmdCopyBufferToImage('))
        self.assertLess(ready, compute.index('SubmitCommandBuffersAndRetire('))


if __name__ == '__main__':
    unittest.main()
