"""Run production bounded CLOCK recycling; never grow the object budget."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_pm4_host_completion_order_execution import extract
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_pipeline_cache.cpp'


class PressureRecycle(unittest.TestCase):
    def test_clock_policy_owner_counts_and_object_ownership(self):
        body = extract(SOURCE.read_text(),
                       'std::unique_ptr<Program::SpecializationSnapshot>\nPipelineCache::RecycleSrtVictimAtObjectLimit(')
        code = r'''
#include <cstdint>
#include <deque>
#include <map>
#include <memory>
#include <stdexcept>
using u64=uint64_t;
#define ASSERT(x) do{if(!(x))throw std::runtime_error(#x);}while(0)
bool enabled=false;
bool ExecutorSrtPressureRecycleEnabled(){return enabled;}
struct Program {
 size_t srt_victim_snapshot_count{};
 struct SpecializationSnapshot { bool valid=true; u64 identity_key{}; };
};
struct Key {Program* program{};u64 identity_key{};
 bool operator<(const Key&o)const {
  return program==o.program?identity_key<o.identity_key:std::less<Program*>{}(program,o.program);
 }
};
struct Entry {std::unique_ptr<Program::SpecializationSnapshot> snapshot;bool referenced{};};
struct Map {
 std::map<Key,Entry> entries;
 struct It {std::map<Key,Entry>::iterator i;Entry& value()const{return i->second;}
  bool operator==(const It&o)const{return i==o.i;}};
 It find(Key k){return {entries.find(k)};} It end(){return {entries.end()};}
 void erase(It it){entries.erase(it.i);}
};
struct PipelineCache {
 using SrtVictimKey=Key;
 static constexpr size_t MaxSrtSnapshotObjects=4;
 size_t srt_snapshot_object_count=4,srt_snapshot_retained_bytes=12345;
 u64 srt_snapshot_victim_evictions{};
 Map srt_snapshot_victims;
 std::deque<Key> srt_snapshot_victim_clock;
 std::unique_ptr<Program::SpecializationSnapshot> RecycleSrtVictimAtObjectLimit();
 void add(Program& owner,u64 id,bool ref){
  auto p=std::make_unique<Program::SpecializationSnapshot>();p->identity_key=id;
  srt_snapshot_victims.entries.emplace(Key{&owner,id},Entry{std::move(p),ref});
  srt_snapshot_victim_clock.push_back({&owner,id});++owner.srt_victim_snapshot_count;
 }
};
''' + body + r'''
int main(){
 PipelineCache c; Program a,b;
 c.add(a,1,true);c.add(b,2,false);
 auto* expected=c.srt_snapshot_victims.entries.find({&b,2})->second.snapshot.get();
 ASSERT(!c.RecycleSrtVictimAtObjectLimit());
 ASSERT(a.srt_victim_snapshot_count==1 && b.srt_victim_snapshot_count==1);
 enabled=true;c.srt_snapshot_object_count=3;
 ASSERT(!c.RecycleSrtVictimAtObjectLimit());
 ASSERT(c.srt_snapshot_victim_clock.size()==2);
 c.srt_snapshot_object_count=4;
 auto recycled=c.RecycleSrtVictimAtObjectLimit();
 ASSERT(recycled.get()==expected && recycled->identity_key==2);
 ASSERT(a.srt_victim_snapshot_count==1 && b.srt_victim_snapshot_count==0);
 ASSERT(c.srt_snapshot_object_count==4 && c.srt_snapshot_retained_bytes==12345);
 ASSERT(c.srt_snapshot_victim_evictions==1);
 ASSERT(c.srt_snapshot_victim_clock.size()==1);
 // CLOCK second chance preserved, and stale clock keys are harmless.
 c.srt_snapshot_victim_clock.push_front({&b,99});
 c.srt_snapshot_victims.entries.begin()->second.referenced=true;
 auto second=c.RecycleSrtVictimAtObjectLimit();
 ASSERT(second && second->identity_key==1 && a.srt_victim_snapshot_count==0);
 ASSERT(!c.RecycleSrtVictimAtObjectLimit());
 ASSERT(c.srt_snapshot_victim_evictions==2);
 ASSERT(c.srt_snapshot_object_count==4 && c.srt_snapshot_retained_bytes==12345);
 // No victim available: safe refusal, not an over-budget allocation.
 c.srt_snapshot_victim_clock.push_back({&a,999});
 ASSERT(!c.RecycleSrtVictimAtObjectLimit());
 ASSERT(c.srt_snapshot_victim_clock.empty());
}
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-srt-pressure-') as tmp:
            path=Path(tmp); src=path/'test.cpp'; exe=path/('test.exe' if os.name=='nt' else 'test')
            src.write_text(code)
            cmd,env,msvc=compiler_command()
            args=([str(src),'/Fe:'+str(exe),'/Fo:'+str(path/'test.obj')]
                  if msvc else [str(src),'-o',str(exe)])
            run=subprocess.run(cmd+args,cwd=path,env=env,capture_output=True,text=True)
            self.assertEqual(run.returncode,0,run.stdout+run.stderr)
            run=subprocess.run([str(exe)],capture_output=True,text=True,timeout=15)
            self.assertEqual(run.returncode,0,run.stdout+run.stderr)

    def test_scope_and_recycled_capacity_accounted_before_replacement(self):
        source=SOURCE.read_text()
        gate=extract(source,'static bool ExecutorSrtPressureRecycleEnabled(')
        self.assertIn('defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)',gate)
        self.assertIn('g_game_serial.empty()',gate)
        self.assertIn('TitleScopedOptimizationMarkerEnabled(',gate)
        store=source[source.index('const auto store_snapshot ='):source.index('auto [it_pgm, new_program]')]
        recycle=store.index('primary_slot = RecycleSrtVictimAtObjectLimit();')
        previous=store.index('const size_t previous_retained_bytes')
        self.assertLess(recycle,previous)
        self.assertLess(previous,store.index('snapshot.valid = false;'))
        self.assertIn('srt_snapshot_object_count >= MaxSrtSnapshotObjects',store)
        self.assertIn('AreSrtMemoryRangesCpuStableSince',store)
        self.assertIn('if (!captured || !stable_capture)',store)
        self.assertIn('snapshot.srt_source_bytes',store)


if __name__=='__main__': unittest.main()
