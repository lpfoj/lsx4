"""Execute actual dirty-region adapter, registry owners and copy lease together."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_amm_immutable_page_watch_execution as watch

ROOT=Path(__file__).resolve().parents[1]

class RetainedCompareLease(unittest.TestCase):
    execute=watch.ImmutablePhysicalPages.execute

    def fixture(self):
        text=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        registry=support.block(text,'struct RegisteredMapping {')+';\n'
        registry+=support.block(text,'class GuestMappingRegistry {')+';\n'
        body='template<bool FreshUpload=false>\n'+support.block(text,'    static bool CompareRetained(').replace(
            '#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)','#if 1')
        body=body.replace('std::memcmp(','TrackedCompare(')
        lease=support.block(text,'    class CopyLease {')+';\n'
        owns=support.block(text,'    bool Owns(const RegisteredMapping* mapping) const')
        proof=ROOT/'src/executor/ps5_desktop/gen5_gpu_content_proof.h'
        captured=ROOT/'src/executor/ps5_desktop/gen5_captured_snapshot_content_proof.h'
        return watch.PREAMBLE+'\n#include "'+proof.as_posix()+'"\n#include "'+captured.as_posix()+'"\n'+r'''
#include <map>
#include <mutex>
#include <limits>
#include <ranges>
constexpr unsigned LSX4_PS5_GUEST_READ=1,LSX4_PS5_GUEST_WRITE=2,LSX4_PS5_GUEST_EXECUTE=4;
'''+registry+r'''
struct{std::mutex mutex;GuestMappingRegistry mappings;std::atomic<bool>shutdown_requested{};}g_runtime;
Watch g_ps5_immutable_pages;
bool hot=true,copy_enabled=true,clean_epoch_enabled=false,fresh_upload_enabled=false;
namespace Lsx4::Ps5Desktop{bool Ps5ClaudeHotPathSelected(){return hot;}}
struct Coordinator{
 struct Gate{};struct Ticket{Gate*gate{};uint64_t version{};explicit operator bool()const{return gate;}};
 bool CurrentGpuVersionOverlaps(uint64_t,size_t)const{return false;}
 bool IsCpuReadableContent(Ticket,uint64_t,size_t)const{return false;}
 Ticket FindCpuReadableContent(uint64_t,size_t){return{};}
}g_ps5_gpu_outputs;
Gen5GpuContentProofStatistics g_ps5_gpu_content_proof_stats;
Gen5CapturedSnapshotStatistics g_ps5_captured_snapshot_stats;
bool Ps5CapturedSnapshotProofSelected(){return false;}
struct CapturedProofUnavailable{
 std::optional<bool>CompareCaptured(uint64_t,std::span<const uint8_t>,Gen5MemoryContentProof&){return std::nullopt;}};
struct Capture:CapturedProofUnavailable{std::span<const uint8_t>CapturedBytes(uint64_t,size_t){return{};}};
Capture*g_active_submit_resource_snapshot{};
std::atomic<bool>tracking{},entered{},release_compare{},inject_fault{};
std::atomic<unsigned>comparisons{};
std::atomic<size_t>last_compare_bytes{};
int TrackedCompare(const void*a,const void*b,size_t n){
 if(tracking){++comparisons;last_compare_bytes=n;entered=true;
  if(inject_fault.exchange(false)){assert(g_ps5_immutable_pages.HandleWriteFault(base));data[0]=3;}
  while(!release_compare)std::this_thread::yield();}
 return std::memcmp(a,b,n);
}
struct GpuGuestMemoryContext{
 static inline std::mutex copy_mutex_;
 uint64_t admitted_generation_{};
 GpuGuestMemoryContext():admitted_generation_(g_runtime.mappings.Generation()){}
 static bool CopyLeaseEnabled(){return copy_enabled;}
 static bool ShaderDependencyBatchSelected(){return clean_epoch_enabled;}
 static bool FreshUploadFlowSelected(){return fresh_upload_enabled;}
 static bool Compare(void*,uint64_t a,std::span<const uint8_t>e){return !memcmp((void*)a,e.data(),e.size());}
'''+lease+owns+body+r'''
};
void begin(Model&m){start(g_ps5_immutable_pages,m);views(g_ps5_immutable_pages);
 g_runtime.mappings.Insert({base,data.size(),3,"original",true});}
'''

    def test_actual_dirty_compare_unlocks_but_unmap_waits_and_replacement_owner_refuses(self):
        self.execute(self.fixture()+r'''
int main(){Model m;begin(m);GpuGuestMemoryContext c;Gen5MemoryContentProof p;
 assert(c.CompareRetained(&c,base,expected(16384),p));
 assert(g_ps5_immutable_pages.HandleWriteFault(base+4096));
 tracking=true;bool equal=false;
 std::thread reader([&]{equal=c.CompareRetained(&c,base,expected(16384),p);});
 while(!entered)std::this_thread::yield();
 assert(g_runtime.mutex.try_lock());g_runtime.mutex.unlock();
 std::atomic<bool>mutation_entered{},mutation_done{};
 std::thread mutation([&]{std::lock_guard l(g_runtime.mutex);mutation_entered=true;
  assert(g_runtime.mappings.EraseExact(base,data.size(),true)==1);data.fill(7);mutation_done=true;});
 while(!mutation_entered)std::this_thread::yield();
 std::this_thread::sleep_for(std::chrono::milliseconds(20));assert(!mutation_done);
 release_compare=true;reader.join();mutation.join();tracking=false;
 assert(equal&&mutation_done&&comparisons==1);
 {std::lock_guard l(g_runtime.mutex);g_runtime.mappings.Insert({base,data.size(),3,"replacement",true});}
 assert(!c.CompareRetained(&c,base,expected(16384),p));
 assert(g_ps5_immutable_pages.Disable());}
''')

    def test_view_republication_and_disable_do_not_leave_a_stale_view_or_certificate(self):
        self.execute(self.fixture()+r'''
int main(){Model m;begin(m);GpuGuestMemoryContext c;Gen5MemoryContentProof p;
 assert(c.CompareRetained(&c,base,expected(16384),p));
 assert(g_ps5_immutable_pages.HandleWriteFault(base+4096));tracking=true;
 bool equal=false;std::thread reader([&]{equal=c.CompareRetained(&c,base,expected(16384),p);});
 while(!entered)std::this_thread::yield();
 std::thread metadata([&]{std::lock_guard l(g_runtime.mutex);
  for(unsigned i=0;i<32;++i)views(g_ps5_immutable_pages);
  assert(g_ps5_immutable_pages.Disable());});metadata.join();
 release_compare=true;reader.join();assert(equal&&!p.session&&comparisons>=2&&last_compare_bytes==16384);
 // Disable can add dirty spans; the LAST comparison is the full fallback.
 {std::lock_guard l(g_runtime.mutex);assert(g_runtime.mappings.EraseExact(base,data.size(),true)==1);}
}
''')

    def test_racing_clean_page_invalidation_keeps_full_fallback_and_no_rearm(self):
        self.execute(self.fixture()+r'''
int main(){Model m;begin(m);GpuGuestMemoryContext c;Gen5MemoryContentProof p;
 assert(c.CompareRetained(&c,base,expected(16384),p));
 assert(g_ps5_immutable_pages.HandleWriteFault(base+4096));auto calls=m.calls;
 tracking=true;release_compare=true;inject_fault=true;
 assert(!c.CompareRetained(&c,base,expected(16384),p));
 assert(!p.session&&comparisons==2&&g_ps5_immutable_pages.region_stats.invalidations==1);
 auto invalidation_calls=m.calls;tracking=false;
 assert(!c.CompareRetained(&c,base,expected(16384),p));assert(m.calls==invalidation_calls);
 assert(invalidation_calls>calls&&g_ps5_immutable_pages.Disable());}
''')

    def test_small_and_disabled_copy_route_keep_the_metadata_lock(self):
        self.execute(self.fixture()+r'''
int main(){Model m;begin(m);GpuGuestMemoryContext c;
 for(unsigned mode=0;mode<2;++mode){Gen5MemoryContentProof p;
  copy_enabled=mode==0;auto n=mode==0?1024:16384;
  tracking=true;entered=false;release_compare=false;bool equal=false;
  std::thread reader([&]{equal=c.CompareRetained(&c,base,expected(n),p);});
  while(!entered)std::this_thread::yield();
  assert(!g_runtime.mutex.try_lock());release_compare=true;reader.join();assert(equal);tracking=false;
 }
 assert(g_ps5_immutable_pages.Disable());}
''')

if __name__=='__main__':unittest.main(verbosity=2)
