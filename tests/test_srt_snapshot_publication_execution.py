"""Execute the production snapshot-admission lambda across a CPU publication.

This tests cache coherence, not The Order's rendered image. The flattened payload
must never be certified using source bytes from a later publication.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.test_pm4_host_completion_order_execution import extract
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_pipeline_cache.cpp'


class SrtSnapshotPublication(unittest.TestCase):
    def test_callers_retain_the_proven_generation(self):
        source = SOURCE.read_text()
        get_program = source[source.index('const auto store_snapshot ='):source.index('PipelineCache::ReplaceShader(')]

        for marker in ('program->info.RefreshFlatBuf(', 'info.RefreshFlatBuf('):
            position = get_program.index(marker)
            sequence = get_program.rfind('const u64 flatten_sequence = CaptureCpuInvalidationSequence();', 0, position)
            self.assertGreaterEqual(sequence, 0)
            self.assertLess(position-sequence, 400)
        self.assertEqual(get_program.count('snapshot_runtime_info, flatten_sequence);'), 2)
        self.assertIn('compilation_runtime_info, flatten_sequence);', get_program)
        self.assertIn('candidate.srt_ranges,\n                                               hit_validation_sequence)', get_program)
        self.assertIn('program_hot_hit_sequence = hit_validation_sequence;', get_program)
        self.assertIn('program_hot_hit->invalidation_sequence = program_hot_hit_sequence;', get_program)
        self.assertNotIn('invalidation_sequence = CaptureCpuInvalidationSequence()', get_program)
        self.assertIn('snapshot.srt_source_bytes,\n                                  snapshot.cpu_invalidation_sequence,', get_program)

    def test_primary_hit_does_not_certify_a_racing_publication(self):
        source = SOURCE.read_text()
        start = source.index('        const bool immutable_cpu_stable =', source.index('if (snapshot_ptr)'))
        end = source.index('        srt_snapshot_gpu_misses +=', start)
        validation = source[start:end]
        code = r'''
#include <algorithm>
#include <cstdint>
#include <functional>
#include <iostream>
#include <vector>
using u64=uint64_t;
struct Snapshot {u64 cpu_invalidation_sequence=10;std::vector<int> srt_ranges{100},srt_source_bytes{111};};
bool CanUseStableSrtEpochHit(bool enabled,bool identity,bool cpu,bool gpu){return enabled&&identity&&cpu&&gpu;}
struct Cache {
 bool immutable_srt_snapshot_cache_enabled{},stable_srt_epoch_hit_enabled{};
 bool identity_matches=true;u64 generation=10,last_relevant_write=0;
 unsigned srt_snapshot_epoch_hits{},srt_snapshot_backing_alias_hits{},srt_snapshot_backing_fallbacks{};
 std::vector<int> srt_backing_validation_scratch,source{111};
 std::function<void()> after_proof;
 void publish(){generation=last_relevant_write=11;source={222};}
 void hook(){if(after_proof){auto f=std::move(after_proof);after_proof={};f();}}
 u64 CaptureCpuInvalidationSequence(){return generation;}
 bool AreSrtMemoryRangesCpuStableSince(const std::vector<int>&,u64 since){
  bool stable=last_relevant_write<=since;hook();return stable;
 }
 bool AreSrtMemoryRangesGpuClean(const std::vector<int>&){return true;}
 bool CaptureSrtBackingBytes(const std::vector<int>&,std::vector<int>& out){out=source;return true;}
 bool DoSrtSourceBytesMatch(const std::vector<int>&,const std::vector<int>& expected){
  bool match=source==expected;hook();return match;
 }
 void record_stable_srt_epoch_hit(){}
 bool hit(Snapshot& snapshot){const u64 validation_sequence=CaptureCpuInvalidationSequence();
''' + validation + r'''
  return source_matches;
 }
};
int main(){
 for(int route=0;route<3;++route){
  Cache c;Snapshot s;c.immutable_srt_snapshot_cache_enabled=route==0;c.stable_srt_epoch_hit_enabled=route==1;
  if(!c.hit(s))return 2;
  c.after_proof=[&]{c.publish();};
  if(c.hit(s)){std::cerr<<"RACING_HIT_ACCEPTED route="<<route<<" proof="
   <<s.cpu_invalidation_sequence<<" current="<<c.generation<<"\n";return 1;}
 }
 std::cout<<"PASS immutable/epoch/byte-validation racing hits rejected\n";
}
'''
        self.run_cpp(code)

    def run_cpp(self, code):
        with tempfile.TemporaryDirectory(prefix='lsx4-srt-publication-') as tmp:
            path = Path(tmp)
            src, exe = path/'test.cpp', path/('test.exe' if os.name == 'nt' else 'test')
            src.write_text(code)
            cmd, env, msvc = compiler_command()
            args = ([str(src), '/Fe:'+str(exe), '/Fo:'+str(path/'test.obj')] if msvc
                    else [str(src), '-o', str(exe)])
            result = subprocess.run(cmd+args, cwd=path, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)

    def test_flatten_to_admission_generation(self):
        source = SOURCE.read_text()
        store = extract(source, 'const auto store_snapshot =') + ';'
        extra = ', flatten_sequence' if 'const u64 flatten_sequence' in store else ''
        code = r'''
#include <algorithm>
#include <cstdint>
#include <functional>
#include <iostream>
#include <memory>
#include <span>
#include <stdexcept>
#include <vector>
using u8=uint8_t; using u32=uint32_t; using u64=uint64_t;
#define CHECK(x) do {if(!(x)) throw std::runtime_error(#x);} while(0)
namespace Shader {
struct SrtMemoryRange {u64 address{},size{};};
using SrtMemoryRanges=std::vector<SrtMemoryRange>;
struct RuntimeInfo {};
struct Info {std::vector<u32> words{111};
 std::span<const u32> FlattenedUserData()const{return words;}};
}
struct Program {
 struct SpecializationSnapshot {
  bool valid{}; u64 identity_key{},cpu_invalidation_sequence{};
  u32 specialization_user_data_mask{}; std::vector<u32> specialization_user_data;
  std::vector<u32> flattened_user_data; Shader::RuntimeInfo runtime_info;
  int binding_start{}; Shader::SrtMemoryRanges srt_ranges;
  std::vector<u8> srt_source_bytes; size_t module_index{};
 };
 size_t specialization_snapshot_count{};
 std::unique_ptr<SpecializationSnapshot> slot;
 auto& SelectSpecializationSnapshotSlot(u64){return slot;}
};
size_t SrtSnapshotRetainedBytes(const Program::SpecializationSnapshot& s){
 return sizeof(s)+s.flattened_user_data.capacity()*4+s.srt_source_bytes.capacity();
}
enum class ExecutorGraphicsShaderTiming {Srt};
struct ExecutorGraphicsShaderTimingScope {
 ExecutorGraphicsShaderTimingScope(void*,ExecutorGraphicsShaderTiming){}
};
struct Cache {
 void* shader_lookup_profile{}; u64 snapshot_key=7;
 std::vector<u32> specialization_user_data{1}; u32 specialization_user_data_mask=1;
 int binding_start{}; bool immutable_srt_snapshot_cache_enabled=true;
 size_t srt_snapshot_object_count{},srt_snapshot_retained_bytes{},srt_snapshot_capacity_rejections{};
 static constexpr size_t MaxSrtSnapshotObjects=4;
 u64 generation=10; std::vector<std::pair<u64,u64>> writes;
 std::vector<u8> source{111}; bool capture_ok=true;
 std::function<void()> during_capture;
 auto RetainSrtVictimSnapshot(Program&,std::unique_ptr<Program::SpecializationSnapshot> p){return p;}
 std::unique_ptr<Program::SpecializationSnapshot> RecycleSrtVictimAtObjectLimit(){return {};}
 u64 CaptureCpuInvalidationSequence(){return generation;}
 void publish(u64 address,u8 value){++generation;writes.emplace_back(generation,address);source={value};}
 bool AreSrtMemoryRangesCpuStableSince(const Shader::SrtMemoryRanges& ranges,u64 since){
  if(generation-since>64)return false;
  for(auto [g,address]:writes)for(auto range:ranges)
   if(g>since && address>=range.address && address<range.address+range.size)return false;
  return true;
 }
 bool CaptureSrtSourceBytes(const Shader::SrtMemoryRanges&,std::vector<u8>& bytes){
  bytes=source;if(during_capture){auto f=std::move(during_capture);during_capture={};f();}
  return capture_ok;
 }
 bool CaptureSrtBackingBytes(const Shader::SrtMemoryRanges&r,std::vector<u8>&b){return CaptureSrtSourceBytes(r,b);}
 void save(Program& program,const Shader::Info& info,u64 flatten_sequence){
  Shader::SrtMemoryRanges ranges{{100,1}}; Shader::RuntimeInfo runtime_info;
''' + store + r'''
  store_snapshot(program,info,std::move(ranges),0,runtime_info''' + extra + r''');
 }
};
int main(){try {
 for(bool immutable:{false,true}){
  Shader::Info info;
  {Cache c;Program p;c.immutable_srt_snapshot_cache_enabled=immutable;
   c.save(p,info,10);CHECK(p.slot && p.slot->valid && p.specialization_snapshot_count==1);
   CHECK(p.slot->flattened_user_data[0]==111 && p.slot->srt_source_bytes[0]==111);}
  // The exact production bug: flatten A; CPU publishes B; admission captures B.
  {Cache c;Program p;c.immutable_srt_snapshot_cache_enabled=immutable;
   c.publish(100,222);c.save(p,info,10);
   if(p.slot && p.slot->valid){std::cerr<<"STALE_ACCEPTED immutable="<<immutable
    <<" flat="<<p.slot->flattened_user_data[0]<<" source="<<int(p.slot->srt_source_bytes[0])
    <<" certifiedGeneration="<<p.slot->cpu_invalidation_sequence<<"\n";return 1;}
   CHECK(p.specialization_snapshot_count==0);}
  {Cache c;Program p;c.immutable_srt_snapshot_cache_enabled=immutable;
   c.during_capture=[&]{c.publish(100,222);};c.save(p,info,10);
   CHECK(!p.slot->valid && p.specialization_snapshot_count==0);}
  // Unrelated invalidation retains the fast path, without a global cache flush.
  {Cache c;Program p;c.immutable_srt_snapshot_cache_enabled=immutable;
   c.publish(200,111);c.save(p,info,10);CHECK(p.slot->valid);}
  {Cache c;Program p;c.immutable_srt_snapshot_cache_enabled=immutable;c.capture_ok=false;
   c.save(p,info,10);CHECK(!p.slot->valid && p.specialization_snapshot_count==0);}
  {Cache c;Program p;c.immutable_srt_snapshot_cache_enabled=immutable;
   c.save(p,info,10);c.publish(100,222);c.save(p,info,10);
   CHECK(!p.slot->valid && p.specialization_snapshot_count==0 && c.srt_snapshot_object_count==1);}
  {Cache c;Program p;c.immutable_srt_snapshot_cache_enabled=immutable;c.generation=100;
   c.save(p,info,10);CHECK(!p.slot->valid);}
 }
 std::cout<<"PASS flatten/admission race, capture race, unrelated publication, failure, counts, history overflow\n";
}catch(const std::exception&e){std::cerr<<e.what()<<"\n";return 2;}}
'''
        self.run_cpp(code)


if __name__ == '__main__':
    unittest.main()
