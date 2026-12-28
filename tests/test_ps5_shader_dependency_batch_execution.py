"""Execute exact dependency batches and the real runtime ownership adapter."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
HEADER = (ROOT/'src/executor/ps5_desktop/shader_compile_dependencies.h').as_posix()
PREAMBLE = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+HEADER+'"\n'+r'''
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstring>
#include <limits>
#include <map>
#include <mutex>
#include <ranges>
#include <string>
#include <thread>
#include <unordered_map>
using namespace Lsx4::Ps5Desktop;
'''

class ShaderDependencyBatch(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_all_words_chunks_changes_and_complete_scalar_fallback(self):
        self.execute(PREAMBLE+r'''
struct Memory {
 std::unordered_map<uint64_t,uint32_t> words;
 unsigned scalar{}, batches{}, mode{};std::vector<size_t> counts;
 static bool Read(void* p,uint64_t a,uint32_t* out){
  auto& m=*static_cast<Memory*>(p);++m.scalar;
  if(m.mode==2 || !m.words.contains(a))return false;
  *out=m.words.at(a);return true;
 }
 static bool Batch(void* p,const uint64_t* a,uint32_t* out,size_t n){
  auto& m=*static_cast<Memory*>(p);++m.batches;m.counts.push_back(n);
  assert(n && n<=64);
  for(size_t i=0;i<n;++i){out[i]=0xbad;
   if(m.mode)return false;
   if(!m.words.contains(a[i]))return false;
   out[i]=m.words.at(a[i]);}
  return true;
 }
};
int main(){
 Memory m;std::array<uint32_t,3> code{1,2,3};ShaderCompileDependencies d;d.SetCode(code);
 ShaderCompileDependencies::Capture c{d,Memory::Read,&m};uint32_t v{};
 for(unsigned i=0;i<193;++i){m.words[0x10000+i*16]=i;assert(c.Read(&c,0x10000+i*16,&v));}
 m.scalar=0;
 assert(d.MatchesBatched(code,Memory::Read,Memory::Batch,&m));
 assert(!m.scalar && m.batches==4 && m.counts==std::vector<size_t>({64,64,64,1}));
 for(unsigned i=0;i<193;++i){++m.words[0x10000+i*16];
  assert(!d.MatchesBatched(code,Memory::Read,Memory::Batch,&m));--m.words[0x10000+i*16];}
 m.mode=1;m.scalar=0;
 assert(d.MatchesBatched(code,Memory::Read,Memory::Batch,&m)&&m.scalar==193);
 m.mode=2;assert(!d.MatchesBatched(code,Memory::Read,Memory::Batch,&m));
 m.mode=0;m.scalar=0;assert(d.MatchesBatched(code,Memory::Read,nullptr,&m)&&m.scalar==193);
 auto calls=m.batches;code[1]=7;assert(!d.MatchesBatched(code,Memory::Read,Memory::Batch,&m));
 assert(m.batches==calls);code[1]=2;
 m.words[0x10000]=9;assert(c.Read(&c,0x10000,&v)&&!d.Complete());
 assert(!d.MatchesBatched(code,Memory::Read,Memory::Batch,&m));
 ShaderCompileDependencies empty;empty.SetCode(code);
 assert(empty.MatchesBatched(code,Memory::Read,Memory::Batch,&m));
 assert(!empty.MatchesBatched(code,nullptr,Memory::Batch,&m));
}
''')

    def runtime_fixture(self):
        text=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        registry=support.block(text,'struct RegisteredMapping {')+';\n'
        registry+=support.block(text,'class GuestMappingRegistry {')+';\n'
        owns=support.block(text,'    bool Owns(const RegisteredMapping* mapping) const')
        read=support.block(text,'    static bool ReadDwords(')
        return PREAMBLE+r'''
constexpr unsigned LSX4_PS5_GUEST_READ=1,LSX4_PS5_GUEST_WRITE=2,LSX4_PS5_GUEST_EXECUTE=4;
'''+registry+r'''
struct {std::mutex mutex;GuestMappingRegistry mappings;std::atomic<bool>shutdown_requested{};}g_runtime;
#define ANDROID_LOG_INFO 4
template<class... T>int __android_log_print(T...){return 0;}
std::array<uint32_t,8> data{1,2,3,4,5,6,7,8},snapshot{11,12,13,14,15,16,17,18};
const uint64_t base=reinterpret_cast<uint64_t>(data.data());
bool physical_allowed=true;unsigned physical_reads{};
bool TransferGpuOnlyAmmLocked(uint64_t a,void*out,size_t n,bool write){
 ++physical_reads;assert(!write && n==4);if(!physical_allowed)return false;
 memcpy(out,(void*)a,n);return true;}
std::atomic<bool>block_copy{},entered{},release_copy{};
struct Snapshot {bool active{};unsigned reads{};
 bool ReadCaptured(uint64_t a,void*out,size_t n){++reads;
  if(block_copy){entered=true;while(!release_copy)std::this_thread::yield();}
  if(!active)return false;
  assert(a>=base&&a+n<=base+sizeof(data));memcpy(out,(uint8_t*)snapshot.data()+a-base,n);return true;}
} capture;
Snapshot*g_active_submit_resource_snapshot=&capture;
struct GpuGuestMemoryContext {
 static inline std::mutex copy_mutex_;
 uint64_t admitted_generation_=g_runtime.mappings.Generation();
'''+owns+read+r'''
};
void insert(unsigned protection=3){g_runtime.mappings.Insert({base,sizeof(data),protection,"original",true});}
'''

    def test_actual_runtime_exact_ranges_snapshot_permission_and_aba(self):
        self.execute(self.runtime_fixture()+r'''
int main(){insert();GpuGuestMemoryContext c;
 std::array<uint64_t,3>a{base,base+12,base+28};std::array<uint32_t,3>out{};
 assert((c.ReadDwords(&c,a.data(),out.data(),3)&&out==std::array<uint32_t,3>({1,4,8})));
 capture.active=true;assert(c.ReadDwords(&c,a.data(),out.data(),3));
 assert((out==std::array<uint32_t,3>({11,14,18})));capture.active=false;
 out.fill(99);a[2]=base+sizeof(data);assert(!c.ReadDwords(&c,a.data(),out.data(),3));
 assert((out==std::array<uint32_t,3>({99,99,99})));a[2]=UINT64_MAX-1;
 assert(!c.ReadDwords(&c,a.data(),out.data(),3));a[2]=base+28;
 assert(!c.ReadDwords(nullptr,a.data(),out.data(),3));
 assert(!c.ReadDwords(&c,a.data(),out.data(),0)&&!c.ReadDwords(&c,a.data(),out.data(),65));
 assert(g_runtime.mappings.EraseExact(base,sizeof(data),true)==1);insert();
 assert(!c.ReadDwords(&c,a.data(),out.data(),3));
 assert(g_runtime.mappings.EraseExact(base,sizeof(data),true)==1);insert(0);
 GpuGuestMemoryContext gpu;physical_allowed=false;
 assert(!gpu.ReadDwords(&gpu,a.data(),out.data(),3));physical_allowed=true;
 assert(gpu.ReadDwords(&gpu,a.data(),out.data(),3)&&physical_reads==4);
 // Snapshot bytes never authorize missing read permission or a later owner.
 assert(g_runtime.mappings.EraseExact(base,sizeof(data),true)==1);insert(2);
 GpuGuestMemoryContext denied;capture.active=true;
 assert(!denied.ReadDwords(&denied,a.data(),out.data(),3));
 assert(g_runtime.mappings.EraseExact(base,sizeof(data),true)==1);
 g_runtime.mappings.Insert({base,4,3,"word0",true});
 g_runtime.mappings.Insert({base+28,4,3,"word7",true});
 GpuGuestMemoryContext sparse;capture.active=false;a[1]=base+28;
 assert(sparse.ReadDwords(&sparse,a.data(),out.data(),2)&&out[0]==1&&out[1]==8);
}
''')

    def test_actual_batch_retains_copy_and_mapping_locks_through_all_reads(self):
        self.execute(self.runtime_fixture()+r'''
int main(){insert();GpuGuestMemoryContext c;std::array<uint64_t,2>a{base,base+28};
 std::array<uint32_t,2>out{};bool ok=false;block_copy=true;
 std::thread reader([&]{ok=c.ReadDwords(&c,a.data(),out.data(),2);});
 while(!entered)std::this_thread::yield();
 assert(!g_runtime.mutex.try_lock());assert(!GpuGuestMemoryContext::copy_mutex_.try_lock());
 std::atomic<bool>mutation_started{},mutated{};
 std::thread mutation([&]{mutation_started=true;std::lock_guard lock{g_runtime.mutex};
  assert(g_runtime.mappings.EraseExact(base,sizeof(data),true)==1);mutated=true;});
 while(!mutation_started)std::this_thread::yield();
 std::this_thread::sleep_for(std::chrono::milliseconds(20));assert(!mutated);
 release_copy=true;reader.join();mutation.join();assert(ok&&mutated&&out[0]==1&&out[1]==8);
}
''')

    def test_real_consumers_preserve_scalar_off_path_and_strict_latched_selection(self):
        text=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        self.assertEqual(text.count('dependencies.MatchesBatched(shader_code,'),2)
        self.assertEqual(text.count('dependencies.Matches(shader_code,'),2)
        self.assertEqual(text.count('GpuGuestMemoryContext::ShaderDependencyBatchSelected()'),4)
        self.assertEqual(text.count('if (GpuGuestMemoryContext::ShaderDependencyBatchSelected())'),2)
        gate=support.block(text,'    static bool ShaderDependencyBatchSelected()')
        fixture=PREAMBLE+r'''
std::atomic<bool>g_ps5_marker_title_ready{};std::string g_ps5_marker_title;
unsigned queries{};
namespace Lsx4::Ps5Desktop{bool Ps5TitleScopedDiagnosticEnabled(const char* name){
 ++queries;assert(std::string(name)=="diag-ps5-resident-attachment-flow-scoped");return true;}}
struct Context{
 // Input-watch poll is a separate established mechanism, not part of this
 // isolated title-latch test. Keep it callable without introducing a marker.
 static void PollInitialInputWatchGate() {}
'''+gate+'\n};\n'
        self.execute(fixture+r'''
int main(){assert(!Context::ShaderDependencyBatchSelected()&&!queries);
 g_ps5_marker_title="PPSA02929";g_ps5_marker_title_ready=true;
 assert(!Context::ShaderDependencyBatchSelected()&&!queries);
 g_ps5_marker_title="PPSA28997";assert(!Context::ShaderDependencyBatchSelected()&&!queries);}
''')
        self.execute(fixture+r'''
int main(){assert(!Context::ShaderDependencyBatchSelected()&&!queries);
 g_ps5_marker_title="PPSA28997";g_ps5_marker_title_ready=true;
 for(unsigned i=0;i<1000;++i)assert(Context::ShaderDependencyBatchSelected());assert(queries==1);}
''')

if __name__ == '__main__': unittest.main(verbosity=2)
