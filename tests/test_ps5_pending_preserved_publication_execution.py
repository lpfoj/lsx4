"""Execute real pending padding assembly, CPU converter and runtime admission."""
from pathlib import Path
import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
PS5 = ROOT/'src/executor/ps5_desktop'
PREAMBLE = '#include "'+(PS5/'gen5_pending_preserved_publication.h').as_posix()+'"\n'+r'''
#include <cassert>
#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <limits>
#include <map>
#include <mutex>
#include <utility>
using namespace Lsx4::Ps5Desktop;
inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}
inline int __builtin_popcount(unsigned v){return std::popcount(v);}
'''


class PendingPreservedPublication(unittest.TestCase):
    def execute(self, source):
        artifacts = os.environ.get('LSX4_PS5_PRESERVED_TEST_ARTIFACTS')
        if not artifacts:
            return execution.ExactSnapshotRetry.execute(self, source)
        root = Path(artifacts)
        root.mkdir(parents=True, exist_ok=True)
        directory = Path(tempfile.mkdtemp(prefix='case-', dir=root))
        cpp, exe = directory/'test.cpp', directory/'test.exe'
        cpp.write_text(source, encoding='utf-8')
        compiler, env, msvc = execution.compiler_command()
        args = [str(cpp), f'/Fe:{exe}'] if msvc else [str(cpp), '-o', str(exe)]
        built = subprocess.run(compiler+args, cwd=directory, env=env, capture_output=True, text=True)
        (directory/'compile.txt').write_text(built.stdout+built.stderr, encoding='utf-8')
        self.assertEqual(built.returncode, 0, str(directory)+'\n'+built.stdout+built.stderr)
        ran = subprocess.run([str(exe)], cwd=directory, capture_output=True, text=True)
        (directory/'run.txt').write_text(ran.stdout+ran.stderr, encoding='utf-8')
        (directory/'manifest.json').write_text(json.dumps({
            'test': self.id(), 'returncode': ran.returncode,
            'source_sha256': hashlib.sha256(cpp.read_bytes()).hexdigest(),
            'exe_sha256': hashlib.sha256(exe.read_bytes()).hexdigest(),
        }, indent=2), encoding='utf-8')
        self.assertEqual(ran.returncode, 0, str(directory)+'\n'+ran.stdout+ran.stderr)

    def test_real_converter_all_layouts_first16_one_source_then_holes_only(self):
        source = (PS5/'vulkan_presenter.cpp').read_text()
        transforms = '\n'.join(execution.block(source, name) for name in (
            'bool GetGen5SwizzlePattern(', 'std::size_t Gen5GuestImageStorageBytes(',
            'bool TransformGen5GuestImage('))
        self.execute(PREAMBLE+transforms+r'''
int main() {
 Gen5PendingRetileCoverageCache cache;
 unsigned complete=0,partial=0;
 for(unsigned mode:{24u,27u})for(unsigned b:{4u,8u,16u})
 for(auto shape:{std::pair{128u,128u},std::pair{640u,360u},std::pair{1920u,1080u}}) {
  auto [w,h]=shape;size_t size=Gen5GuestImageStorageBytes(w,h,mode,b),linear=size_t(w)*h*b;
  Gen5GpuDetilePlan plan;assert(MakeGen5GpuRetilePlan(mode,w,h,b,size,linear,plan));
  auto coverage=cache.FindCoverage(plan);assert(coverage&&coverage->ValidFor(size));
  coverage->complete?++complete:++partial;
  std::vector<uint8_t> input(linear),gpu(size,0xee),fresh(size),published(size);
  for(size_t i=0;i<linear;++i)input[i]=uint8_t(i*97u^(i>>8));
  for(uint32_t word=0;word<plan.word_count;++word) {
   uint32_t byte=word*4,z=byte/plan.linear_slice_bytes,local=byte%plan.linear_slice_bytes;
   uint32_t pixel=local/b,x=pixel%w,y=pixel/w;
   uint32_t address=z*plan.source_slice_bytes+
    (plan.tables[x]^plan.tables[w+y]^plan.tables[w+2*h+z])+
    plan.tables[w+h+y]+local%b;
   std::memcpy(gpu.data()+address,input.data()+byte,4);
  }
  Gen5PendingRetileCandidate candidate{gpu,true,coverage};
  Gen5PendingRetileVerification old;old.remaining=0;
  Gen5PendingPreservedVerification verify;
  unsigned reads=0,cpus=0,writes=0;
  for(unsigned iteration=0;iteration<18;++iteration) {
   for(size_t i=0;i<size;++i)fresh[i]=uint8_t(i*29u+iteration);
   auto reference=fresh;
   assert(TransformGen5GuestImage(false,input,reference,mode,w,h,b,true,0,false,false,false));
   auto result=Gen5PublishPendingPreservedBytes(size,true,candidate,gpu,old,verify,
    [&](auto output,auto active,auto oracle){++reads;
     assert(oracle.empty()==(iteration>=16));
     assert(Gen5ReadPreservedRangesFromSource(fresh,output,active,oracle));
     // A second full guest read would now falsely mismatch. CPU reference MUST
     // use the source snapshot returned by this same callback invocation.
     std::fill(fresh.begin(),fresh.end(),0xd1);return true;},
    [&](auto bytes){++cpus;return TransformGen5GuestImage(false,input,bytes,mode,w,h,b,true,0,false,false,false);},
    [&](auto bytes){++writes;std::memcpy(published.data(),bytes.data(),size);return true;});
   assert(result.handled&&result.published&&result.used_gpu&&published==reference);
   assert(result.guest_read_bytes==(iteration<16?size:size-linear));
   assert(result.scratch_bytes_avoided==(iteration<16?0:size));
   assert(!verify.disabled&&verify.remaining==(iteration<16?15-iteration:0));
  }
  assert(reads==18&&writes==18&&cpus==16);
 }
 assert(complete&&partial);
}
''')

    def test_retirement_refusal_mismatch_write_failure_and_invalid_ranges(self):
        self.execute(PREAMBLE+r'''
#include <cstdlib>
static bool fail_next=false;
void* operator new(std::size_t size){if(fail_next){fail_next=false;throw std::bad_alloc();}
 if(auto* p=std::malloc(size?size:1))return p;throw std::bad_alloc();}
void operator delete(void* p) noexcept{std::free(p);}
int main(){
 Gen5GpuDetilePlan plan;assert(MakeGen5GpuRetilePlan(27,640,360,4,983040,921600,plan));
 Gen5PendingRetileCoverageCache cache;auto coverage=cache.FindCoverage(plan);assert(coverage);
 std::vector<uint8_t> gpu(983040,0x31),fresh(983040,0x91),written;
 Gen5PendingRetileCandidate candidate{gpu,true,coverage};
 Gen5PendingRetileVerification old;old.remaining=0;Gen5PendingPreservedVerification verify;
 unsigned reads=0,cpus=0,writes=0;bool read_ok=true,cpu_ok=true,write_ok=true,mismatch=false;
 auto read=[&](auto output,auto active,auto oracle){++reads;
  if(!read_ok){output.back()=0x19;return false;}
  return Gen5ReadPreservedRangesFromSource(fresh,output,active,oracle);};
 auto cpu=[&](auto output){++cpus;if(!cpu_ok)return false;
  for(auto run:coverage->runs)std::memset(output.data()+run.offset,mismatch?0x77:0x31,run.bytes);return true;};
 auto write=[&](auto output){++writes;written.assign(output.begin(),output.end());return write_ok;};
 auto run=[&](bool retired=true){return Gen5PublishPendingPreservedBytes(gpu.size(),retired,candidate,gpu,old,verify,read,cpu,write);};
 assert(!run(false).handled&&reads==0&&writes==0);
 old.remaining=1;assert(!run().handled&&reads==0);old.remaining=0;
 old.disabled=true;assert(!run().handled&&reads==0);old.disabled=false;
 candidate.retired=false;assert(!run().handled&&reads==0);candidate.retired=true;
 auto before=gpu;auto other=gpu;candidate.bytes=other;
 assert(!run().handled&&reads==0&&gpu==before);candidate.bytes=gpu;
 fail_next=true;assert(!run().handled&&reads==0&&!fail_next);
 read_ok=false;assert(!run().handled&&writes==0&&verify.remaining==16);read_ok=true;
 cpu_ok=false;auto failed=run();assert(failed.handled&&!failed.published&&!failed.used_gpu&&writes==0&&verify.remaining==16);cpu_ok=true;
 mismatch=true;auto different=run();assert(different.handled&&different.published&&!different.used_gpu&&verify.disabled&&writes==1);
 for(auto span:coverage->runs)for(size_t i=span.offset;i<span.offset+span.bytes;++i)assert(written[i]==0x77);
 unsigned last=reads;assert(!run().handled&&reads==last); // Sticky disable, no next mutation.
 verify={};mismatch=false;write_ok=false;auto no_write=run();assert(no_write.handled&&!no_write.published&&!no_write.used_gpu);
 std::array<uint8_t,32> source{},destination{},oracle{};destination.fill(0xa1);
 std::array<Gen5PendingRetileRun,2> good{{{4,4},{16,8}}};auto unchanged=destination;
 assert(Gen5ReadPreservedRangesFromSource(source,destination,good,oracle));
 destination=unchanged;auto bad=good;bad[1]={28,8};
 assert(!Gen5ReadPreservedRangesFromSource(source,destination,bad,oracle)&&destination==unchanged);
 bad=good;bad[1]={4,4};assert(!Gen5ReadPreservedRangesFromSource(source,destination,bad)&&destination==unchanged);
 bad=good;bad[1]={17,4};assert(!Gen5ReadPreservedRangesFromSource(source,destination,bad)&&destination==unchanged);
 assert(!Gen5ReadPreservedRangesFromSource(source,destination,good,destination)&&destination==unchanged);
 assert(!Gen5ReadPreservedRangesFromSource(source,std::span<uint8_t>{destination.data(),16},good)&&destination==unchanged);
 auto* high=reinterpret_cast<uint8_t*>(UINTPTR_MAX-8);
 assert(!Gen5ReadPreservedRangesFromSource({high,32},destination,good)&&destination==unchanged);
}
''')

    def test_actual_runtime_whole_snapshot_precedence_mapping_generation_gpu_only(self):
        source=(PS5/'runtime_api.cpp').read_text()
        registry=execution.block(source,'struct RegisteredMapping {')+';\n'
        registry+=execution.block(source,'class GuestMappingRegistry {')+';\n'
        captured=execution.block(source,'    std::span<const std::uint8_t> CapturedBytes(')+'\n'
        captured+=execution.block(source,'    bool ReadCaptured(')+'\n'
        context=execution.block(source,'bool Ps5GpuCopyLeaseSelected(')+'\n'
        context+=execution.block(source,'class GpuGuestMemoryContext {')+';\n'
        resolver=execution.block(source,'VulkanGen5ReadPreservedBytes ResolveVulkanGen5ReadPreservedBytes(')
        self.execute(PREAMBLE+'#include "'+(PS5/'agc_color_metadata.h').as_posix()+'"\n'+r'''
#include <string>
#define __ANDROID__ 1
#define LSX4_PS5_DESKTOP_PATH 1
#define F_OK 0
int access(const char*,int){return 0;}
constexpr unsigned LSX4_PS5_GUEST_READ=1,LSX4_PS5_GUEST_WRITE=2,LSX4_PS5_GUEST_EXECUTE=4;
namespace Lsx4::Ps5Desktop {bool Ps5TitleScopedDiagnosticEnabled(const char*){return true;}}
'''+registry+r'''
struct {std::mutex mutex;GuestMappingRegistry mappings;std::atomic<bool> shutdown_requested=false;
 size_t active_gpu_memory_contexts=0;}g_runtime;
struct Snapshot {struct Range {uint64_t address;std::vector<uint8_t> bytes;};
'''+captured+r'''
 std::vector<Range> ranges;};
thread_local Snapshot* g_active_submit_resource_snapshot=nullptr;
unsigned physical_reads=0;bool TransferGpuOnlyAmmLocked(uint64_t,void*,size_t,bool){++physical_reads;return false;}
void ObserveActiveSubmitWrite(uint64_t,const void*,size_t){}
bool Ps5DirectClearDiagnosticPreserved(){return false;}
'''+context+r'''
using VulkanGen5ReadBytes=bool(*)(void*,uint64_t,void*,size_t);
using VulkanGen5ReadPreservedBytes=bool(*)(void*,uint64_t,std::span<uint8_t>,std::span<const Gen5PendingRetileRun>,std::span<uint8_t>);
'''+resolver+r'''
bool wrapper(void* c,uint64_t a,void* p,size_t s){return GpuGuestMemoryContext::Read(c,a,p,s);}
int main(){
 std::array<uint8_t,65536> memory{},output{},oracle{},whole{};memory.fill(0x11);output.fill(0xa7);
 const auto address=reinterpret_cast<uint64_t>(memory.data());
 std::array<Gen5PendingRetileRun,2> active{{{0,4096},{8192,49152}}};
 auto install=[&](unsigned rights){g_runtime.mappings.Clear();g_runtime.mappings.Insert({address,memory.size(),rights,"owner",true});};
 install(3);GpuGuestMemoryContext first;Snapshot snapshot;g_active_submit_resource_snapshot=&snapshot;
 // A small captured hole must NOT override the original whole-span fallback.
 snapshot.ranges.push_back({address+4096,std::vector<uint8_t>(4096,0x22)});
 assert(GpuGuestMemoryContext::Read(&first,address,whole.data(),whole.size())&&whole==memory);
 assert(GpuGuestMemoryContext::ReadPreserved(&first,address,output,active,oracle));
 assert(oracle==memory&&output[4096]==0x11&&output[60000]==0x11&&output[0]==0xa7);
 // First WHOLE containing range wins, not an earlier narrow range or later full range.
 snapshot.ranges.push_back({address,std::vector<uint8_t>(memory.size(),0x33)});
 snapshot.ranges.push_back({address,std::vector<uint8_t>(memory.size(),0x44)});
 assert(GpuGuestMemoryContext::ReadPreserved(&first,address,output,active,oracle));
 assert(oracle[0]==0x33&&oracle.back()==0x33&&output[4096]==0x33&&output[60000]==0x33);
 assert(GpuGuestMemoryContext::Read(&first,address,whole.data(),whole.size()));
 assert(std::equal(oracle.begin(),oracle.end(),whole.begin()));
 assert(ResolveVulkanGen5ReadPreservedBytes(&GpuGuestMemoryContext::Read)==&GpuGuestMemoryContext::ReadPreserved);
 assert(!ResolveVulkanGen5ReadPreservedBytes(wrapper)&&!ResolveVulkanGen5ReadPreservedBytes(nullptr));
 auto unchanged=output;auto oldoracle=oracle;
 install(3);assert(!GpuGuestMemoryContext::ReadPreserved(&first,address,output,active,oracle)&&output==unchanged&&oracle==oldoracle);
 // Even if each hole could be individually read, missing whole-span authority refuses BEFORE writes.
 g_runtime.mappings.Clear();g_runtime.mappings.Insert({address,32768,3,"half-a",true});
 g_runtime.mappings.Insert({address+32768,32768,3,"half-b",true});GpuGuestMemoryContext split;
 assert(!GpuGuestMemoryContext::ReadPreserved(&split,address,output,active,oracle)&&output==unchanged&&oracle==oldoracle);
 install(0);GpuGuestMemoryContext gpu_only;
 assert(!GpuGuestMemoryContext::ReadPreserved(&gpu_only,address,output,active,oracle)&&physical_reads==0&&output==unchanged);
 assert(!GpuGuestMemoryContext::Read(&gpu_only,address,whole.data(),whole.size())&&physical_reads==1);
 install(3);GpuGuestMemoryContext current;g_runtime.shutdown_requested=true;
 assert(!GpuGuestMemoryContext::ReadPreserved(&current,address,output,active,oracle)&&output==unchanged);
}
''')


if __name__=='__main__':
    unittest.main()
