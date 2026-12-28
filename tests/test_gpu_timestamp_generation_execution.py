"""Execute the production slot selector with delayed GPU query resets.

VK_QUERY_RESULT_WITH_AVAILABILITY_BIT may report a prior use until the queued
reset executes. CPU submit age is not evidence of current-generation completion.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_scheduler.cpp'


class TimestampGeneration(unittest.TestCase):
    def test_production_selector(self):
        source = SOURCE.read_text()
        body = source.split('void Scheduler::CollectGpuTimestampSample() const {', 1)[1]
        body = body.split('    std::array<u64, 4> values{};', 1)[0]
        self.assertNotIn('Wait(', body)
        self.assertNotIn('Refresh(', body)
        body = body.replace('return;', 'return InvalidGpuTimestampSlot;')
        code = r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <limits>
#include <mutex>
using u64=std::uint64_t; using u32=std::uint32_t;
enum class GpuTimestampSlotState { Free, Recording, Pending };
struct Slot { GpuTimestampSlotState state{}; u64 submit_ordinal{}, logical_tick{}; };
struct Completion {
 u64 completed{}; bool lost{};
 bool IsFree(u64 tick) const { return !lost && completed>=tick; }
};
struct Scheduler {
 static constexpr u32 GpuTimestampPairCount=64, InvalidGpuTimestampSlot=~u32{0};
 bool gpu_timestamp_enabled=true, gpu_timestamp_query_pool=true;
 u64 gpu_timestamp_submit_ordinal=130;
 mutable std::mutex gpu_timestamp_slots_mutex;
 std::array<Slot,GpuTimestampPairCount> gpu_timestamp_slots{};
 Completion master_semaphore;
 u32 Select() const {
''' + body + r'''
 return oldest_slot;
 }
};
int main() {
 Scheduler s;
 constexpr auto none=Scheduler::InvalidGpuTimestampSlot;
 constexpr auto pending=GpuTimestampSlotState::Pending;
 // This query's previous generation is still available; reset+new writes
 // for logical tick 101 have been submitted but have not executed.
 bool old_top_available=true, old_bottom_available=true;
 s.gpu_timestamp_slots[0]={pending,101,101};
 s.master_semaphore.completed=100;
 assert(old_top_available && old_bottom_available);
 assert(s.Select()==none); // even though 29 newer submissions were recorded
 s.master_semaphore.completed=101;
 assert(s.Select()==0); // now reset+both new writes are complete
 // Recycling the same slot again must not admit generation 101 as 165.
 s.gpu_timestamp_submit_ordinal=200;
 s.gpu_timestamp_slots[0]={pending,165,165};
 assert(s.Select()==none);
 s.master_semaphore.completed=165;
 assert(s.Select()==0);
 // Recording, unpublished, and terminal slots must never be consumed.
 s.gpu_timestamp_slots[0].logical_tick=0;
 assert(s.Select()==none);
 s.gpu_timestamp_slots[0]={GpuTimestampSlotState::Recording,100,100};
 assert(s.Select()==none);
 s.gpu_timestamp_slots[0]={pending,100,100};
 s.master_semaphore.lost=true;
 assert(s.Select()==none);
 s.master_semaphore.lost=false;
 s.gpu_timestamp_slots[1]={pending,99,99};
 assert(s.Select()==1); // preserve oldest-completed ordering
 s.gpu_timestamp_enabled=false;
 assert(s.Select()==none);
}
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-timestamp-generation-') as tmp:
            directory=Path(tmp)
            src=directory/'test.cpp'
            exe=directory/('test.exe' if os.name=='nt' else 'test')
            src.write_text(code)
            cmd,env,msvc=compiler_command()
            args=([str(src), '/Fe:'+str(exe), '/Fo:'+str(directory/'test.obj')]
                  if msvc else [str(src), '-o', str(exe)])
            result=subprocess.run(cmd+args,cwd=directory,env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            subprocess.run([str(exe)],check=True,timeout=10)


if __name__=='__main__': unittest.main()
