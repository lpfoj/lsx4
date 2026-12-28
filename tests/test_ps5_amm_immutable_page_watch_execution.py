"""Execute the real one-shot physical write authority, including real host faults.

No emulator/phone run, no guest save mutation. Temporary compiler artifacts are
removed by TemporaryDirectory; all source is the production header.
"""
from pathlib import Path
import re
import hashlib
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
PREAMBLE = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "' + (
    ROOT/'src/executor/ps5_desktop/amm_immutable_page_watch.h').as_posix() + '"\n' + r'''
#include <array>
#include <cassert>
#include <thread>
#include <chrono>
using namespace Lsx4::Ps5Desktop;
using Watch = AmmImmutablePageWatch;
alignas(4096) std::array<uint8_t,32768> data{};
std::array<uint8_t,32768> source{};
uint64_t base = reinterpret_cast<uint64_t>(data.data());
struct Model {
 Watch* watch{}; std::vector<std::pair<uint64_t,uint32_t>> operations;
 unsigned calls{}, fail_at{}, interrupt_at{}; bool restore_fail{}, faulted{};
 std::atomic<bool> block{}, entered{}, release{};
 ~Model(){if(watch)watch->Disable();}
 static bool Protect(void* p,uint64_t a,size_t n,uint32_t rights) noexcept {
  auto& m=*static_cast<Model*>(p); assert(n==4096 || n==16384); ++m.calls;
  m.operations.push_back({a,rights});
  if(m.block && rights==3){m.entered=true;while(!m.release)std::this_thread::yield();}
  if(m.interrupt_at==m.calls){m.interrupt_at=0;m.faulted=m.watch->HandleWriteFault(base);}
  return m.calls!=m.fail_at && !(m.restore_fail && rights==3);
 }
 uint32_t Rights(uint64_t a){for(auto i=operations.rbegin();i!=operations.rend();++i)if(i->first==a)return i->second;return 3;}
};
void start(Watch&w,Model&m){m.watch=&w;m.operations.reserve(512);assert(w.Enable(32768,4096,Model::Protect,&m));}
void views(Watch&w){std::array<Watch::View,2> v{{{base,16384,0,3},{base+16384,16384,0,3}}};assert(w.ReplaceViews(v));}
auto expected(size_t n=4096){return std::span<const uint8_t>{source.data(),n};}
'''


class ImmutablePhysicalPages(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_relinquished_pages_cannot_restore_over_a_new_protection_owner(self):
        self.execute(PREAMBLE + r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p,q;
 assert(w.Compare(base,expected(),p)==true);
 assert(w.Compare(base+4096,expected(),q)==true);
 assert(w.RelinquishVirtual(base,4096));
 auto calls=m.calls;
 assert(!w.HandleWriteFault(base+17)&&!w.HandleWriteFault(base+16384+17));
 assert(!w.Compare(base,expected(),p).has_value());
 assert(w.ExposeVirtual(base,4096)&&w.ExposePhysical(0,4096));
 views(w);assert(m.calls==calls); // Neither old metadata nor republish widens rights.
 assert(w.Compare(base+4096,expected(),q)==true); // Unrelated static input still fast.
 assert(w.Disable());
 for(size_t i=calls;i<m.operations.size();++i)
  assert(m.operations[i].first!=base&&m.operations[i].first!=base+16384);
 assert(!w.RelinquishVirtual(UINT64_MAX-1,4));
}
''')

    def test_relinquish_drains_a_delayed_signal_restore_and_failure_stays_owned(self):
        self.execute(PREAMBLE + r'''
struct Delayed{
 std::atomic<bool>entered{},release{},first{true};
 std::atomic<unsigned>restores{};
 static bool Protect(void*p,uint64_t,size_t,uint32_t rights)noexcept{
  auto&m=*static_cast<Delayed*>(p);
  if(rights==3){++m.restores;if(m.first.exchange(false)){
   m.entered=true;while(!m.release)std::this_thread::yield();}}
  return true;
 }
};
int main(){
 {Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;
  assert(w.Compare(base,expected(),p)==true);m.restore_fail=true;
  assert(!w.RelinquishVirtual(base,4096));m.restore_fail=false;
  assert(w.HandleWriteFault(base));assert(w.RelinquishVirtual(base,4096));
  assert(!w.HandleWriteFault(base));}
 Watch w;Delayed m;assert(w.Enable(32768,4096,Delayed::Protect,&m));views(w);
 Gen5MemoryContentProof p;assert(w.Compare(base,expected(),p)==true);
 std::thread old_fault([&]{assert(w.HandleWriteFault(base));});
 while(!m.entered)std::this_thread::yield();
 std::atomic<bool>finished{};
 std::thread transfer([&]{assert(w.RelinquishVirtual(base,4096));finished=true;});
 std::this_thread::sleep_for(std::chrono::milliseconds(20));assert(!finished);
 m.release=true;old_fault.join();transfer.join();assert(finished);
 auto calls=m.restores.load();assert(!w.HandleWriteFault(base));
 assert(w.ExposeVirtual(base,4096)&&w.Disable());assert(m.restores==calls);
}
''')

    def test_arm64_signal_adapter_claims_only_bounded_data_write_records(self):
        header=(ROOT/'src/executor/ps5_desktop/arm64_write_fault.h').as_posix()
        self.execute(PREAMBLE+'\n#include "'+header+'"\n'+r'''
int main(){std::array<uint8_t,128> r{};
 auto set=[&](unsigned at,uint32_t magic,uint32_t n,uint64_t esr){
  memcpy(r.data()+at,&magic,4);memcpy(r.data()+at+4,&n,4);memcpy(r.data()+at+8,&esr,8);};
 for(unsigned ec=0;ec<64;++ec)for(unsigned wr=0;wr<2;++wr){
  set(0,0x45535201,16,(uint64_t(ec)<<26)|(wr?64:0));
  assert(IsArm64DataWriteFault(r)==(wr&&(ec==0x24||ec==0x25)));}
 set(0,0x46508001,32,0);set(32,0x45535201,16,(uint64_t(0x24)<<26)|64);
 assert(IsArm64DataWriteFault(r));
 for(unsigned n:{0u,7u,8u,15u,17u,0xfffffff0u}){
  set(0,0x45535201,n,(uint64_t(0x24)<<26)|64);assert(!IsArm64DataWriteFault(r));}
 set(0,0x45535201,16,(uint64_t(0x24)<<26)|64);
 for(unsigned n=0;n<16;++n)assert(!IsArm64DataWriteFault({r.data(),n}));
 r.fill(0);assert(!IsArm64DataWriteFault(r));}
''')

    def private_adapter(self):
        runtime = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        return PREAMBLE + r'''
#include <algorithm>
struct AmmGuestMapping {uint64_t address,byte_count,direct_offset;uint32_t guest_protection;};
constexpr uint64_t Ps5DirectMemorySize=16384;
Watch g_ps5_immutable_pages;
using Ps5WatchView=Watch::View;
std::vector<Ps5WatchView> g_ps5_private_watch_views;
uint64_t g_ps5_next_private_watch_id=Ps5DirectMemorySize;
struct{std::vector<AmmGuestMapping> amm_guest_mappings;}g_runtime;
''' + '\n'.join(support.block(runtime, name) for name in (
            'bool Ps5PublishWatchViewsLocked(', 'bool Ps5PrivateWatchOverlapsLocked(',
            'void Ps5WatchNewPrivateRegionLocked(', 'bool Ps5ForgetPrivateWatchRegionLocked('))

    def test_actual_private_flexible_owner_is_watched_and_amm_domain_is_independent(self):
        self.execute(self.private_adapter() + r'''
int main(){Model m;start(g_ps5_immutable_pages,m);
 g_runtime.amm_guest_mappings.push_back({base,4096,0,3});
 assert(Ps5PublishWatchViewsLocked(g_runtime.amm_guest_mappings));
 Ps5WatchNewPrivateRegionLocked(base+16384,4096,3);
 assert(g_ps5_private_watch_views.size()==1 && g_ps5_private_watch_views[0].physical==16384);
 Gen5MemoryContentProof amm,priv;
 assert(g_ps5_immutable_pages.Compare(base,expected(),amm)==true);
 assert(g_ps5_immutable_pages.Compare(base+16384,expected(),priv)==true);
 for(int i=0;i<10;++i)assert(g_ps5_immutable_pages.Compare(base+16384,expected(),priv)==true);
 assert(g_ps5_immutable_pages.stats.certified==10);
 assert(g_ps5_immutable_pages.HandleWriteFault(base+16384));
 assert(!g_ps5_immutable_pages.Compare(base+16384,expected(),priv).has_value());
 assert(g_ps5_immutable_pages.Compare(base,expected(),amm)==true);
 assert(Ps5ForgetPrivateWatchRegionLocked(base+16384,4096));
 assert(!g_ps5_immutable_pages.HandleWriteFault(base+16384));
 Ps5WatchNewPrivateRegionLocked(base+16384,4096,3);
 assert(g_ps5_private_watch_views[0].physical==20480); // New owner, not recycled VA.
 auto count=g_ps5_immutable_pages.stats.comparisons.load();
 assert(g_ps5_immutable_pages.Compare(base+16384,expected(),priv)==true);
 assert(g_ps5_immutable_pages.stats.comparisons==count+1); // Old certificate cannot hit.
 assert(Ps5PublishWatchViewsLocked({})); // Removing AMM does not drop private metadata.
 assert(g_ps5_immutable_pages.Compare(base+16384,expected(),priv)==true);
 assert(g_ps5_immutable_pages.Disable());}
''')

    def test_actual_private_kernel_exposure_and_failed_unmap_restoration(self):
        self.execute(self.private_adapter() + r'''
int main(){Model m;start(g_ps5_immutable_pages,m);
 Ps5WatchNewPrivateRegionLocked(base,8192,3);
 Gen5MemoryContentProof p;
 assert(g_ps5_immutable_pages.ExposeVirtual(base,4096));
 assert(!g_ps5_immutable_pages.Compare(base,expected(),p).has_value());
 assert(g_ps5_immutable_pages.Compare(base+4096,expected(),p)==true);
 m.restore_fail=true;
 assert(!Ps5ForgetPrivateWatchRegionLocked(base,8192));
 assert(g_ps5_private_watch_views.size()==1 && g_ps5_immutable_pages.OverlapsVirtual(base,8192));
 m.restore_fail=false;assert(Ps5ForgetPrivateWatchRegionLocked(base,8192));
 assert(g_ps5_private_watch_views.empty());
 assert(!g_ps5_immutable_pages.HandleWriteFault(base+4096));
 Ps5WatchNewPrivateRegionLocked(base,4096,7); // Executable ownership never admitted.
 assert(g_ps5_private_watch_views.empty());
 g_ps5_next_private_watch_id=Watch::MaxPhysicalBytes;
 Ps5WatchNewPrivateRegionLocked(base,4096,3);assert(g_ps5_private_watch_views.empty());
 assert(g_ps5_immutable_pages.Disable());}
''')

    def test_private_mapping_adapter_only_publishes_new_owned_anonymous_regions(self):
        runtime=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        allocate=support.block(runtime,'std::uint8_t* AllocateLowGuestRegionLocked(')
        self.assertIn('MAP_PRIVATE | MAP_ANONYMOUS',allocate)
        for name in ('bool TryReserveVirtualRange(', 'bool TryMapFlexibleMemory('):
            body=support.block(runtime,name)
            self.assertLess(body.index('GuestWriteU64Locked(in_out_address, address)'),
                            body.index('Ps5WatchNewPrivateRegionLocked'))
            self.assertLess(body.index('owned_guest_mappings.push_back'),
                            body.index('Ps5WatchNewPrivateRegionLocked'))
        register=support.block(runtime,'bool RegisterMappingLocked(')
        self.assertLess(register.index('g_ps5_immutable_pages.Disable'),register.index('mappings.EraseAt'))
        unmap=runtime[runtime.index('const auto found = std::ranges::find(\n                    g_runtime.owned_guest_mappings'):]
        self.assertLess(unmap.index('Ps5ForgetPrivateWatchRegionLocked'),unmap.index('owned_guest_mappings.erase'))
        self.assertLess(unmap.index('Ps5ForgetPrivateWatchRegionLocked'),unmap.index('munmap('))
        self.assertIn('active_gpu_memory_contexts != 0u',unmap[:unmap.index('munmap(')])

    def test_actual_runtime_adapter_keeps_permissions_captured_source_and_dirty_fallback(self):
        runtime = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        compare = support.block(runtime, '    static bool CompareRetained(')
        self.execute(PREAMBLE + r'''
#include <mutex>
constexpr unsigned LSX4_PS5_GUEST_READ=1;
struct Mapping{};bool admitted=true;Mapping mapping;
struct Registry{Mapping* Find(uint64_t,size_t,unsigned){return admitted?&mapping:nullptr;}};
struct{std::mutex mutex;Registry mappings;}g_runtime;
Watch g_ps5_immutable_pages;
struct {bool CurrentGpuVersionOverlaps(uint64_t,size_t) const {return false;}} g_ps5_gpu_outputs;
struct Capture{bool selected=false;std::array<uint8_t,4096> bytes{};
 std::span<const uint8_t> CapturedBytes(uint64_t,size_t n){return selected?std::span<const uint8_t>{bytes.data(),n}:std::span<const uint8_t>{};}};
Capture* g_active_submit_resource_snapshot=nullptr;
struct GpuGuestMemoryContext{bool owned=true;static inline std::mutex copy_mutex_;
 bool Owns(const Mapping*m){return m&&owned;}
 static bool Compare(void*,uint64_t a,std::span<const uint8_t>b){return admitted&&!memcmp((void*)a,b.data(),b.size());}
''' + compare + r'''
};
int main(){Model m;start(g_ps5_immutable_pages,m);views(g_ps5_immutable_pages);
 GpuGuestMemoryContext c;Gen5MemoryContentProof p;
 assert(c.CompareRetained(&c,base,expected(),p));assert(p.session);
 assert(c.CompareRetained(&c,base,expected(),p));assert(g_ps5_immutable_pages.stats.certified==1);
 admitted=false;assert(!c.CompareRetained(&c,base,expected(),p));admitted=true;
 c.owned=false;assert(!c.CompareRetained(&c,base,expected(),p));c.owned=true;
 Capture snap;snap.selected=true;snap.bytes[61]=19;g_active_submit_resource_snapshot=&snap;
 assert(!c.CompareRetained(&c,base,expected(),p));assert(!p.session);
 source[61]=19;assert(c.CompareRetained(&c,base,expected(),p));assert(!p.session);
 g_active_submit_resource_snapshot=nullptr;source[61]=0;
 assert(c.CompareRetained(&c,base,expected(),p));assert(p.session);
 assert(g_ps5_immutable_pages.HandleWriteFault(base));data[10]=5;
 assert(!c.CompareRetained(&c,base,expected(),p));source[10]=5;
 assert(c.CompareRetained(&c,base,expected(),p));assert(!p.session);
 assert(g_ps5_immutable_pages.Disable());}
''')

    def test_ps4_runtime_preprocessed_tokens_match_frozen_control(self):
        baseline = ROOT.parent/'tlou-gold-vivo-20261006/native-candidates/sons-hot-key-20261020/source-frozen/src/executor/ps5_desktop/runtime_api.cpp'
        self.assertEqual(hashlib.sha256(baseline.read_bytes()).hexdigest(),
            'e31a0d4b56132062728aa711da1e1ea95cfc6145f81e511e81b48c3abc188c3f')
        compiler, env, msvc = support.compiler_command()
        tokens = []
        with tempfile.TemporaryDirectory(prefix='lsx4-watch-ps4-') as folder:
            cpp = Path(folder)/'compare.cpp'
            for path in (baseline, ROOT/'src/executor/ps5_desktop/runtime_api.cpp'):
                source = re.sub(r'^\s*#include[^\n]*', '', path.read_text(), flags=re.M)
                cpp.write_text('#define __ANDROID__ 1\n'+source.replace('__LINE__', 'TEST_LINE'))
                result = subprocess.run(compiler+(['/EP', str(cpp)] if msvc else ['-E','-P',str(cpp)]),
                    cwd=folder, env=env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
                tokens.append(re.findall(r'\w+|[^\s]',result.stdout))
        self.assertEqual(tokens[0],tokens[1])

    def test_actual_mutation_kernel_and_signal_adapters_are_wired_in_safe_order(self):
        runtime = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        amm = (ROOT/'src/executor/ps5_desktop/amm_runtime_memory.inl').read_text()
        handler = support.block(runtime, 'void Ps5FexSignalHandler(')
        self.assertLess(handler.index('HandleWriteFault'), handler.index('api->handle_host_signal'))
        self.assertIn('information->si_code == SEGV_ACCERR', handler)
        self.assertLess(handler.index('IsArm64DataWriteFault'),handler.index('HandleWriteFault'))
        access = support.block(runtime, 'bool HasAccessLocked(')
        self.assertIn('access & LSX4_PS5_GUEST_WRITE', access)
        self.assertIn('ExposeVirtual(address, byte_count, reason)', access)
        self.assertIn('ExposureReason::Unknown', access)
        self.assertLess(amm.index('BeforeNewAlias(direct_offset'), amm.index('void* allocation = mmap'))
        self.assertLess(amm.index('Ps5PublishWatchViewsLocked(survivors)'), amm.index('if (munmap('))
        physical = support.block(runtime, 'bool TransferGpuOnlyAmmLocked(')
        self.assertLess(physical.index('ExposePhysical'), physical.index('? pwrite('))
        active = support.block(runtime, 'bool EnsurePs5FexActive(')
        self.assertLess(active.index('CommitActivation'), active.index('g_ps5_immutable_pages.Enable'))
        self.assertIn('g_runtime.amm_guest_mappings.empty()', active)
        self.assertIn('g_runtime.callbacks.invoke_hle == &InvokeAndroidFallbackHle', active)
        self.assertIn('Ps5TitleScopedDiagnosticEnabled("diag-ps5-immutable-page-watch-scoped")', active)

    def test_real_clean_certificate_and_alias_write_invalidates_before_store(self):
        self.execute(PREAMBLE + r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof proof;
 assert(w.Compare(base,expected(),proof)==true);assert(w.stats.comparisons==1);
 assert(m.Rights(base)==1 && m.Rights(base+16384)==1);
 for(int i=0;i<100;++i)assert(w.Compare(base,expected(),proof)==true);
 assert(w.stats.comparisons==1 && w.stats.certified==100);
 assert(w.HandleWriteFault(base+16384+17)); // Writer has NOT executed its store yet.
 assert(m.Rights(base)==3 && m.Rights(base+16384)==3);
 assert(!w.Compare(base,expected(),proof).has_value()); // No premature clean epoch.
 data[17]=9;assert(!w.Compare(base,expected(),proof).has_value());
 data[17]=0;assert(!w.Compare(base,expected(),proof).has_value()); // ABA cannot rearm.
 assert(w.stats.certified==100);assert(w.Disable());}
''')

    def test_host_kernel_pointer_exposure_is_permanent_even_before_first_watch(self):
        self.execute(PREAMBLE + r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;
 assert(w.ExposeVirtual(base+16384+7,1));
 assert(!w.Compare(base,expected(),p).has_value());assert(m.calls==0);
 assert(w.Compare(base+4096,expected(),p)==true);
 assert(w.ExposePhysical(4096+3,1));assert(!w.Compare(base+4096,expected(),p).has_value());
 assert(m.Rights(base+4096)==3 && m.Rights(base+16384+4096)==3);}
''')

    def test_first_map_can_watch_but_new_physical_alias_cannot_resurrect_it(self):
        self.execute(PREAMBLE + r'''
int main(){Watch w;Model m;start(w,m);assert(w.BeforeNewAlias(0,16384));views(w);
 Gen5MemoryContentProof p;assert(w.Compare(base,expected(),p)==true);
 assert(w.BeforeNewAlias(0,16384));assert(!w.Compare(base,expected(),p).has_value());
 assert(w.ExposeVirtual(base,16384));std::array<Watch::View,1> v{{{base+16384,16384,0,3}}};
 assert(w.ReplaceViews(v));assert(!w.HandleWriteFault(base));
 assert(!w.Compare(base+16384,expected(),p).has_value());
 assert(w.ReplaceViews({}));assert(w.BeforeNewAlias(0,16384));views(w);
 assert(!w.Compare(base,expected(),p).has_value());}
''')

    def test_fault_during_protection_restores_alias_protected_after_the_fault(self):
        self.execute(PREAMBLE + r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;
 m.interrupt_at=1;assert(!w.Compare(base,expected(),p).has_value());assert(m.faulted);
 assert(m.Rights(base)==3 && m.Rights(base+16384)==3);assert(p.session==0);
 assert(!w.Compare(base,expected(),p).has_value());}
''')

    def test_partial_protection_failure_restores_and_disqualifies_without_certifying(self):
        self.execute(PREAMBLE + r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;
 m.fail_at=2;assert(!w.Compare(base,expected(),p).has_value());assert(!p.session);
 assert(m.Rights(base)==3 && m.Rights(base+16384)==3);assert(w.stats.comparisons==0);
 m.fail_at=0;assert(!w.Compare(base,expected(),p).has_value());}
''')

    def test_failed_restore_keeps_signal_metadata_and_blocks_mutation(self):
        self.execute(PREAMBLE + r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;
 assert(w.Compare(base,expected(),p)==true);m.restore_fail=true;
 assert(!w.Disable() && !w.Enabled() && w.NeedsRestore());
 assert(!w.ReplaceViews({}));assert(!w.ExposeVirtual(base,4096));
 assert(!w.BeforeNewAlias(0,4096));assert(!w.HandleWriteFault(base));
 m.restore_fail=false;assert(w.HandleWriteFault(base));assert(w.Disable());
 assert(!w.NeedsRestore());assert(!w.HandleWriteFault(base));}
''')

    def test_rejects_readonly_fault_execute_alias_gaps_and_invalid_metadata(self):
        self.execute(PREAMBLE + r'''
int main(){Watch w;Model m;start(w,m);
 std::array<Watch::View,2> v{{{base,4096,0,3},{base+16384,4096,0,1}}};assert(w.ReplaceViews(v));
 Gen5MemoryContentProof p;assert(w.Compare(base,expected(),p)==true);
 assert(!w.HandleWriteFault(base+16384));assert(w.Compare(base,expected(),p)==true);
 assert(!w.Compare(base+4095,expected(),p).has_value());
 v[1].protection=5;assert(w.ExposePhysical(0,4096));assert(w.ReplaceViews(v));
 assert(!w.Compare(base,expected(),p).has_value());
 v[0].address+=1;assert(!w.ReplaceViews(v));v[0].address-=1;
 v[1].address=base;assert(!w.ReplaceViews(v));v[1].address=base+16384;
 v[1].physical=32768;assert(!w.ReplaceViews(v));}
''')

    def test_proof_belongs_to_exact_immutable_source_and_full_content(self):
        self.execute(PREAMBLE + r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;
 assert(w.Compare(base,expected(),p)==true);auto old=w.stats.comparisons.load();
 std::array<uint8_t,4096> other{};other[4095]=1;
 assert(w.Compare(base,other,p)==false);assert(w.stats.comparisons==old+1 && !p.session);
 other[4095]=0;assert(w.Compare(base,other,p)==true);
 Gen5MemoryContentProof new_owner;assert(w.Compare(base,other,new_owner)==true);
 assert(w.stats.comparisons==old+3);assert(w.Disable());
 assert(!w.Compare(base,other,new_owner).has_value());
 assert(!w.Enable(32768,4096,Model::Protect,&m));}
''')

    def test_mapping_publication_waits_for_old_signal_reader_without_runtime_lock(self):
        self.execute(PREAMBLE + r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;
 assert(w.Compare(base,expected(),p)==true);m.block=true;
 std::thread fault([&]{assert(w.HandleWriteFault(base));});
 while(!m.entered)std::this_thread::yield();std::atomic<bool> published{}, started{};
 std::thread mutation([&]{started=true;assert(w.ReplaceViews({}));published=true;});
 while(!started)std::this_thread::yield();std::this_thread::sleep_for(std::chrono::milliseconds(10));
 assert(!published);m.release=true;fault.join();mutation.join();assert(published);
 assert(!w.HandleWriteFault(base));}
''')

    def test_actual_host_write_fault_on_shared_alias_and_kernel_exposure(self):
        self.execute(PREAMBLE + r'''
#ifdef _WIN32
#define NOMINMAX
#include <windows.h>
Watch* active;
LONG CALLBACK Handler(EXCEPTION_POINTERS* e){
 if(e->ExceptionRecord->ExceptionCode==EXCEPTION_ACCESS_VIOLATION &&
    e->ExceptionRecord->ExceptionInformation[0]==1 &&
    active->HandleWriteFault(e->ExceptionRecord->ExceptionInformation[1]))return EXCEPTION_CONTINUE_EXECUTION;
 return EXCEPTION_CONTINUE_SEARCH;}
bool ProtectReal(void*,uint64_t a,size_t n,uint32_t p)noexcept{DWORD old;
 return VirtualProtect(reinterpret_cast<void*>(a),n,(p&2)?PAGE_READWRITE:PAGE_READONLY,&old)!=0;}
int main(){HANDLE h=CreateFileMappingW(INVALID_HANDLE_VALUE,nullptr,PAGE_READWRITE,0,65536,nullptr);assert(h);
 auto* a=(uint8_t*)MapViewOfFile(h,FILE_MAP_ALL_ACCESS,0,0,65536);
 auto* b=(uint8_t*)MapViewOfFile(h,FILE_MAP_ALL_ACCESS,0,0,65536);assert(a&&b);
 Watch w;active=&w;auto handler=AddVectoredExceptionHandler(1,Handler);assert(handler);
 assert(w.Enable(65536,4096,ProtectReal,nullptr));std::array<Watch::View,2> v{{
  {(uint64_t)a,65536,0,3},{(uint64_t)b,65536,0,3}}};assert(w.ReplaceViews(v));
 Gen5MemoryContentProof p;assert(w.Compare((uint64_t)a,expected(),p)==true);
 assert(w.Compare((uint64_t)a,expected(),p)==true);assert(w.stats.certified==1);
 volatile uint8_t* writer=b;writer[83]=77;assert(a[83]==77 && w.stats.faults==1);
 assert(!w.Compare((uint64_t)a,expected(),p).has_value());
 writer[83]=0;assert(!w.Compare((uint64_t)a,expected(),p).has_value());
 assert(w.Compare((uint64_t)a+4096,expected(),p)==true);
 assert(w.ExposeVirtual((uint64_t)b+4096,4096));writer[4096]=45;
 assert(a[4096]==45 && w.stats.faults==1);assert(w.Disable());
 RemoveVectoredExceptionHandler(handler);UnmapViewOfFile(a);UnmapViewOfFile(b);CloseHandle(h);}
#else
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;
 assert(w.Compare(base,expected(),p)==true);assert(w.HandleWriteFault(base));}
#endif
''')


if __name__ == '__main__':
    unittest.main()
