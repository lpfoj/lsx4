"""Execute the actual final-owner pool through both immutable image caches."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT/'src/executor/ps5_desktop'
HEADER = BASE/'gen5_final_owner_allocation_pool.h'
PREAMBLE = '#define LSX4_PS5_DESKTOP_PATH 1\n'+''.join(
    '#include "'+(BASE/name).as_posix()+'"\n' for name in
    ('gen5_final_owner_allocation_pool.h', 'gen5_shared_sampled_cache.h',
     'gen5_protected_sampled_cache.h', 'gen5_retired_resource_pool.h'))+r'''
#include <cassert>
#include <cstdlib>
#include <cstring>
#include <thread>
using namespace Lsx4::Ps5Desktop;
bool no_alloc{}, fail_new{};
void*operator new(size_t n){assert(!no_alloc);if(fail_new){fail_new=false;throw std::bad_alloc();}
 if(auto*p=std::malloc(n?n:1))return p;throw std::bad_alloc();}
void operator delete(void*p)noexcept{std::free(p);}void operator delete(void*p,size_t)noexcept{std::free(p);}
struct Resource {unsigned handle{},value{};};
std::array<unsigned,1024>destroyed{},devices{},routes{};
void(*on_destroy)(){};
struct Direct {unsigned device=7,route=1;void operator()(Resource&r)noexcept{
 assert(r.handle);if(on_destroy)on_destroy();assert(++destroyed[r.handle]==1);
 devices[r.handle]=device;routes[r.handle]=route;r={};}};
using Key=std::array<uint64_t,16>;
using Pool=Gen5FinalOwnerAllocationPool<Key,Resource,Direct>;
using Shared=Gen5SharedSampledCache<Key,Resource,Pool::CacheDeleter>;
using Protected=Gen5ProtectedSampledCache<Key,Resource,Pool::CacheDeleter>;
constexpr Pool::Domain domain{7,11};
Pool::Receipt receipt(Key k={},size_t bytes=4096){return{domain,k,bytes,true};}
auto source(std::span<const uint8_t> bytes){auto p=std::make_unique<uint8_t[]>(bytes.size());std::memcpy(p.get(),bytes.data(),bytes.size());return p;}
'''


class FinalOwnerAllocation(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_wide_idle_entries_keep_byte_budget_generation_and_late_pins(self):
        self.execute(PREAMBLE+r'''
using Wide=Gen5FinalOwnerAllocationPool<Key,Resource,Direct,64,64u<<20,512>;
int main(){
 Wide p;assert(!p.OpenWithIdleEntries({7,11},513));assert(!p.OpenWithIdleEntries({7,11},0));
 assert(p.Open({7,11})&&p.Snapshot().entry_limit==64);
 assert(!p.OpenWithIdleEntries({7,11},512));p.Close();
 assert(p.OpenWithIdleEntries({7,11},512));
 assert(p.Snapshot().entry_limit==512&&p.Snapshot().byte_limit==(64u<<20));
 no_alloc=true;
 for(unsigned i=0;i<512;++i){Key k{};k[0]=i;Resource r{i+1,100+i};
  p.MakeDeleter({{7,11},k,4096,true},Direct{})(r);assert(!r.handle);}
 assert(p.Snapshot().entries==512&&p.Snapshot().bytes==512*4096&&p.Snapshot().destroys==0);
 // Full creation key and the maximum allocation size still gate every hit.
 Key k{};k[0]=511;Resource r;
 assert(!p.Take({7,12},k,4096,r));assert(!p.Take({7,11},k,4095,r));
 assert(p.Take({7,11},k,4096,r)&&r.handle==512&&r.value==611);
 auto late=p.MakeDeleter({{7,11},k,4096,true},Direct{31,9});
 p.Close();assert(!destroyed[512]);no_alloc=false;
 assert(p.OpenWithIdleEntries({7,12},512));no_alloc=true;late(r);no_alloc=false;
 assert(destroyed[512]&&devices[512]==31&&routes[512]==9&&p.Snapshot().entries==0);
 p.Close();for(unsigned i=1;i<=512;++i)assert(destroyed[i]);
 // More slots do NOT raise the byte budget: evict only already idle resources.
 Wide bounded;assert(bounded.OpenWithIdleEntries({7,13},512));
 for(unsigned i=0;i<70;++i){Key key{};key[0]=i;Resource large{600+i,0};
  bounded.MakeDeleter({{7,13},key,1u<<20,true},Direct{})(large);}
 assert(bounded.Snapshot().bytes==(64u<<20)&&bounded.Snapshot().entries==64&&bounded.Snapshot().destroys==6);
 bounded.Close();
}
''')

    def test_restart_qualified_capacity_preserves_legacy_limits_and_late_owner_close(self):
        self.execute(PREAMBLE+r'''
using LargePool=Gen5FinalOwnerAllocationPool<Key,Resource,Direct,32,64u<<20,128>;
int main(){
 constexpr size_t M=1024u*1024u;
 auto policy=Gen5FrameResourceBudget::Select(true,24ull*1024*M,16ull*1024*M);
 LargePool legacy;assert(legacy.Open({7,11},{}));
 assert(legacy.Snapshot().entry_limit==32&&legacy.Snapshot().byte_limit==64*M);
 assert(!legacy.Open({7,11},policy)); // No resize even with zero idle entries.
 legacy.Close();assert(legacy.Open({7,11},policy));
 assert(legacy.Snapshot().entry_limit==128&&legacy.Snapshot().byte_limit==256*M);
 Key key{};no_alloc=true;
 for(unsigned i=0;i<128;++i){key[0]=i;Resource r{400+i,0};
  legacy.MakeDeleter({{7,11},key,2*M,true},Direct{})(r);assert(!r.handle);}
 assert(legacy.Snapshot().entries==128&&legacy.Snapshot().bytes==256*M);
 auto late=legacy.MakeDeleter({{7,11},key,2*M,true},Direct{31,9});
 Resource checked{};assert(legacy.Take({7,11},key,2*M,checked));
 assert(checked.handle==527&&!destroyed[527]);
 assert(!legacy.Open({7,11})&&!legacy.Open({7,12},policy));
 legacy.Close();assert(!destroyed[527]);no_alloc=false;
 assert(legacy.Open({7,12},policy));
 no_alloc=true;late(checked);no_alloc=false;
 assert(destroyed[527]&&devices[527]==31&&routes[527]==9);
 assert(legacy.Snapshot().entries==0&&legacy.Snapshot().bytes==0);
 legacy.Close();for(unsigned i=400;i<528;++i)assert(destroyed[i]);
 // An ordinary pool cannot admit the extended capacity accidentally.
 Pool ordinary;assert(ordinary.Open(domain,policy));
 assert(ordinary.Snapshot().entry_limit==32&&ordinary.Snapshot().byte_limit==64*M);
}
''')

    def test_scene_switch_replaces_idle_title_allocations_instead_of_permanent_refusal(self):
        self.execute(PREAMBLE+r'''
int main(){Pool pool;assert(pool.Open(domain));Key key{};
 for(unsigned i=0;i<32;++i){key[0]=i;Resource title{300+i,0};pool.MakeDeleter(receipt(key),Direct{})(title);}
 // A complete title working set must not permanently exclude combat shapes.
 // Only idle allocations in THIS recycler can be evicted; real draw pins are
 // elsewhere and their old legal final-owner lifetime is still mandatory.
 key[0]=999;Resource combat{332,0};no_alloc=true;
 pool.MakeDeleter(receipt(key),Direct{})(combat);Resource checkout{};
 assert(pool.Take(domain,key,4096,checkout)&&checkout.handle==332);
 pool.MakeDeleter(receipt(key),Direct{})(checkout);no_alloc=false;
 assert(pool.Snapshot().entries==32&&pool.Snapshot().bytes==32*4096);
 pool.Close();for(unsigned i=0;i<33;++i)assert(destroyed[300+i]);
}
''')

    def test_real_shared_and_protected_cache_pins_gate_return_then_full_fresh_producer(self):
        self.execute(PREAMBLE+r'''
int main(){Pool pool;assert(pool.Open(domain));Key key{};key[0]=5;Shared shared;Protected protected_cache;
 std::array<uint8_t,16>fresh{};fresh[15]=0x31;auto s=source(fresh);Resource r{1,0x31};
 auto pin=shared.AdoptRetired(key,s,16,r,4096,11,{true,true,true},pool.MakeDeleter(receipt(key),Direct{}));
 assert(pin&&!r.handle&&!s);auto draw=shared.FindReady(key,fresh,11);assert(draw);
 shared.ClearLookup();pin.reset();assert(!pool.Snapshot().entries&&!destroyed[1]);
 Resource checkout{};assert(!pool.Take(domain,key,SIZE_MAX,checkout));
 // Only AFTER its actual retirement does the adapter release this last draw.
 no_alloc=true;draw.reset();assert(pool.Snapshot().entries==1);
 assert(pool.Take(domain,key,4096,checkout)&&checkout.handle==1&&!destroyed[1]);no_alloc=false;
 // Allocation reuse does NOT grant old content. A different full source and
 // complete new producer are required before the immutable cache owns it.
 fresh[15]^=0x5A;checkout.value=fresh[15];s=source(fresh);
 auto second=shared.AdoptRetired(key,s,16,checkout,4096,11,{true,true,true},pool.MakeDeleter(receipt(key),Direct{}));
 auto wrong=fresh;wrong[15]^=1;assert(!shared.FindReady(key,wrong,11));assert(shared.FindReady(key,fresh,11));
 shared.ClearLookup();second.reset();assert(pool.Take(domain,key,4096,checkout));
 auto reserved=protected_cache.Reserve(key,11,4096,pool.MakeDeleter(receipt(key),Direct{}));assert(reserved);
 Gen5ProtectedOutputTicket ticket{&pool,7,0x4000,16,5};protected_cache.Adopt(std::move(reserved),checkout,ticket);
 auto readback=protected_cache.Find(key,11,[&](auto&t){return t.version==7;});assert(readback);
 protected_cache.ClearLookup();assert(!pool.Snapshot().entries&&!destroyed[1]);
 no_alloc=true;readback.reset();assert(pool.Snapshot().entries==1);no_alloc=false;
 // An unadopted reservation never owns/destroys any raw image.
 auto unadopted=protected_cache.Reserve(key,11,4096,pool.MakeDeleter(receipt(key),Direct{}));unadopted.reset();
 pool.Close();assert(destroyed[1]&&!pool.Snapshot().entries);
}
''')

    def test_exact_creation_device_generation_budget_refusal_and_by_value_destroy(self):
        self.execute(PREAMBLE+r'''
int main(){Pool pool;assert(pool.Open(domain));Key key{};key[0]=2;
 Resource r{10,99};no_alloc=true;pool.MakeDeleter(receipt(key),Direct{23,3})(r);no_alloc=false;assert(!r.handle);
 Resource out{};assert(!pool.Take({8,11},key,SIZE_MAX,out));assert(!pool.Take({7,12},key,SIZE_MAX,out));
 for(unsigned i=0;i<key.size();++i){auto other=key;other[i]^=1;assert(!pool.Take(domain,other,SIZE_MAX,out));}
 assert(!pool.Take(domain,key,4095,out)&&pool.Snapshot().entries==1);
 assert(pool.Take(domain,key,4096,out)&&out.handle==10&&out.value==99);
 pool.MakeDeleter(receipt(key),Direct{23,3})(out);
 for(unsigned mode=0;mode<6;++mode){auto cert=receipt(key);if(mode==0)cert.creation_admitted=false;
  if(mode==1)cert.domain.device=8;if(mode==2)cert.domain.generation=12;if(mode==3)cert.allocation_bytes=0;
  if(mode==4)cert.allocation_bytes=SIZE_MAX;if(mode==5)cert.domain={};
  Resource bad{11+mode,0};no_alloc=true;pool.MakeDeleter(cert,Direct{29,7})(bad);no_alloc=false;
  assert(destroyed[11+mode]&&devices[11+mode]==29&&routes[11+mode]==7);}
 pool.Close();assert(destroyed[10]&&devices[10]==23&&routes[10]==3);
 Pool oom;fail_new=true;assert(!oom.Open(domain)&&!fail_new);Resource fallback{20,0};
 oom.MakeDeleter(receipt(),Direct{31,9})(fallback);assert(destroyed[20]&&devices[20]==31);
}
''')

    def test_idle_eviction_callback_outside_lock_revalidates_concurrent_close(self):
        self.execute(PREAMBLE+r'''
Pool*observed{};unsigned callbacks{};
void close_during_eviction(){++callbacks;on_destroy=nullptr;observed->Close();}
int main(){Pool pool;observed=&pool;assert(pool.Open(domain));Key key{};
 for(unsigned i=0;i<32;++i){key[0]=i;Resource r{700+i,0};pool.MakeDeleter(receipt(key),Direct{})(r);}
 on_destroy=close_during_eviction;key[0]=999;Resource incoming{732,0};
 no_alloc=true;pool.MakeDeleter(receipt(key),Direct{41,9})(incoming);no_alloc=false;
 assert(callbacks==1&&!pool.Snapshot().open&&!pool.Snapshot().entries);
 for(unsigned i=700;i<=732;++i)assert(destroyed[i]);assert(devices[732]==41&&routes[732]==9);
}
''')

    def test_concurrent_late_owners_close_reopen_no_callbacks_under_pool_lock(self):
        self.execute(PREAMBLE+r'''
Pool*observed{};void inspect(){assert(!observed->Snapshot().open);}
int main(){Pool pool;observed=&pool;assert(pool.Open(domain));Protected cache;Key key{};
 std::array<Protected::Pin,16>pins;
 for(unsigned i=0;i<16;++i){key[0]=i;auto r=Resource{100+i,0};auto p=cache.Reserve(key,11,4096,pool.MakeDeleter(receipt(key),Direct{}));
  cache.Adopt(std::move(p),r,{&pool,i+1,0x4000,16,5});pins[i]=cache.Find(key,11,[](auto&){return true;});assert(pins[i]);}
 cache.ClearLookup();assert(!pool.Snapshot().entries);std::array<std::thread,16>threads;
 for(unsigned i=0;i<16;++i)threads[i]=std::thread([p=std::move(pins[i])]()mutable{p.reset();});
 for(auto&t:threads)t.join();assert(pool.Snapshot().entries==16);on_destroy=inspect;pool.Close();on_destroy=nullptr;
 for(unsigned i=0;i<16;++i)assert(destroyed[100+i]);
 auto late=pool.MakeDeleter(receipt(),Direct{37,8});assert(pool.Open({7,12}));Resource r{150,0};
 no_alloc=true;late(r);no_alloc=false;assert(destroyed[150]&&devices[150]==37&&!pool.Snapshot().entries);
 Pool moved(std::move(pool));assert(moved.Snapshot().open);moved.Close();
}
''')

    def test_fixed_byte_count_limits_and_combined_old_pool_budget(self):
        self.execute(PREAMBLE+r'''
int main(){Pool pool;assert(pool.Open(domain));Key key{};
 for(unsigned i=0;i<32;++i){Resource r{200+i,0};key[0]=i;no_alloc=true;
  pool.MakeDeleter(receipt(key,2u<<20),Direct{})(r);no_alloc=false;}
 assert(pool.Snapshot().entries==32&&pool.Snapshot().bytes==(64u<<20));Resource extra{232,0};
 pool.MakeDeleter(receipt(key),Direct{})(extra);assert(!destroyed[232]&&destroyed[200]);
 assert(pool.Snapshot().entries==32&&pool.Snapshot().bytes<=(64u<<20));
 Gen5RetiredResourcePool<Key,Resource> old(256u<<20,64);
 Resource a{233,0},b{234,0};assert(old.Return(key,a,128u<<20,true,Direct{}));assert(old.Return(key,b,128u<<20,true,Direct{}));
 old.SetBudget(192u<<20,Direct{});assert(old.RetainedBytes()<=192u<<20);assert(destroyed[233]);
 assert(old.RetainedBytes()+pool.Snapshot().bytes<=256u<<20);pool.Close();
 for(unsigned i=200;i<=232;++i)assert(destroyed[i]);
 old.SetBudget(256u<<20,Direct{});old.Clear(Direct{});assert(destroyed[234]);
}
''')

    def test_adapter_only_checked_creation_and_real_retired_handoffs_no_shared_content_shortcut(self):
        text=(BASE/'vulkan_presenter.cpp').read_text()
        self.assertIn('g_pipeline_cache_title == "PPSA28997" &&\n        Ps5TitleScopedDiagnosticEnabled("diag-ps5-resident-allocation-flow-scoped")',text)
        create=support.block(text,'    const auto create_image =') if '    const auto create_image =' in text else ''

        start=text.index('const auto record_sampled_creation =')
        take=text.index('presenter.shared_image_allocations.Take(',start)
        self.assertLess(text.rfind('support.result != VK_SUCCESS',0,take),take)
        self.assertLess(text.rfind('const VkImageCreateInfo image_info',0,take),take)
        self.assertIn('return record_sampled_creation();',text[take:take+700])
        self.assertIn('StampGen5ImageAllocation(resource, image.allocation_key, image.allocation_pool_eligible,',text)
        self.assertIn('presenter.shared_image_allocations.Close();',support.block(text,'void DestroyPresenter('))
        assignment=text.index('presenter.frame_resource_budget=')
        opening=text.index('const auto open_image_allocations =')
        self.assertLess(assignment,opening)
        factory=support.block(text,'    const auto open_image_allocations =')
        self.assertIn('presenter.shared_image_allocations.Open(domain, presenter.frame_resource_budget)',factory)
        self.assertIn('!open_image_allocations()',text[opening:opening+1500])
        self.assertIn('diag-ps5-reference-allocation-capacity-scoped',text[assignment:assignment+220])
        self.assertIn('? frame_budget : Gen5FrameResourceBudget{};',text[assignment:assignment+220])
        adopt=support.block(text,'bool AdoptGen5SharedSampledAfterRetirement(')
        self.assertIn('!retired_success || !creation_admitted',adopt)
        self.assertIn('MakeGen5SharedImageDeleter',adopt)




        self.assertIn('const auto compare = fresh_candidate ? compare_fresh_sampled : compare_retained_sampled;',text)
        self.assertIn('? compare(submitted_memory_context, guest.guest_address, expected, proof)',text)
        self.assertIn(': compare_sampled_bytes(submitted_memory_context, guest.guest_address, expected);',text)
        self.assertIn('if (!Gen5RetiredSampledCreationCompatible(retired, receipt, shape, created.image, created.view, key))',text)

    def test_actual_more_idle_shapes_does_not_enable_larger_rejected_budgets(self):
        text=(BASE/'vulkan_presenter.cpp').read_text()
        factory=support.block(text,'    const auto open_image_allocations =')+';'
        for enabled in (False,True):
            self.execute(PREAMBLE+('\n#define LSX4_PS5_IMAGE_IDLE_SHAPES 1\n' if enabled else '')+r'''
using Gen5SharedImageAllocationPool=Gen5FinalOwnerAllocationPool<Key,Resource,Direct,32,64u<<20,128>;
struct PresenterDouble {
 void* device=reinterpret_cast<void*>(7);uint64_t graphics_pipeline_device_generation=11;
 bool reference_combat_flow{};
 Gen5FrameResourceBudget frame_resource_budget;
 Gen5SharedImageAllocationPool shared_image_allocations;
};
bool open(PresenterDouble& presenter){FACTORY return open_image_allocations();}
int main(){
 unsigned handle=1;
 for(bool selected:{false,true})for(bool qualified:{false,true}){
  PresenterDouble p;p.reference_combat_flow=selected;
  p.frame_resource_budget=Gen5FrameResourceBudget::Select(qualified,24ull<<30,16ull<<30);
  assert(open(p));auto stats=p.shared_image_allocations.Snapshot();
  const size_t expected=qualified||(ENABLED&&selected)?128:32;
  assert(stats.entry_limit==expected&&stats.byte_limit==(qualified?256u:64u)*1024u*1024u);
  assert(p.frame_resource_budget.Qualified()==qualified);
  for(unsigned i=0;i<70;++i){Key key{};key[0]=i;Resource r{handle++,i};
   p.shared_image_allocations.MakeDeleter({{7,11},key,1024,true},Direct{})(r);}
  stats=p.shared_image_allocations.Snapshot();
  assert(stats.entries==(expected==128?70:32)&&stats.bytes==stats.entries*1024);
  assert(stats.destroys==(expected==128?0:38));
  p.shared_image_allocations.Close();
 }
}
'''.replace('FACTORY',factory).replace('ENABLED',str(int(enabled))))

    def test_ps4_header_empty(self):
        compiler,env,msvc=support.compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-final-owner-ps4-') as directory:
            cpp=Path(directory)/'test.cpp';cpp.write_text('#include "'+HEADER.as_posix()+'"\nint preserved;')
            result=subprocess.run(compiler+(['/EP',str(cpp)] if msvc else ['-E','-P',str(cpp)]),cwd=directory,env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            text=re.sub(r'^\s*#pragma once\s*$','',result.stdout,flags=re.M)
            self.assertEqual(re.findall(r'\w+|[^\s]',text),['int','preserved',';'])


if __name__=='__main__':unittest.main()
