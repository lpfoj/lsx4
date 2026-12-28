"""Reproduce an in-flight buffer working set without relaxing any retirement."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT=Path(__file__).resolve().parents[1]
HEADER=ROOT/'src/executor/ps5_desktop/gen5_retired_resource_pool.h'


class FrameBufferRecycler(unittest.TestCase):
    execute=support.ExactSnapshotRetry.execute

    def test_retired_burst_working_set_preserves_budget_payload_and_exclusive_checkout(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+HEADER.as_posix()+'"\n'+r'''
#include <array>
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
using Key=std::array<uint64_t,3>;
struct Buffer{unsigned handle{};std::array<unsigned,8> bytes{};};
unsigned run(bool wide){
 Gen5RetiredResourcePool<Key,Buffer> pool(512u*1024u*1024u,64);
 assert(!pool.SetEmptyEntryLimit(0)&&!pool.SetEmptyEntryLimit(4097));
 if(wide)assert(pool.SetEmptyEntryLimit(1024));
 unsigned created{},destroyed{};
 auto destroy=[&](Buffer& b){assert(b.handle);b={};++destroyed;};
 for(unsigned frame=0;frame<20;++frame){
  std::array<Buffer,768> active{};
  for(unsigned i=0;i<active.size();++i){
   const Key key{sizeof(Buffer),i%4,1};
   if(!pool.TakeBufferShape(key,active[i]))active[i].handle=++created;
   assert(active[i].handle);
   // Same producer initialization as the adapter: no old payload authority.
   active[i].bytes.fill(frame+100);
   assert(!pool.Return(key,active[i],sizeof(Buffer),false,destroy));
   assert(active[i].handle&&active[i].bytes[0]==frame+100);
  }
  // Only this real-retirement boundary may transfer an allocation back.
  for(unsigned i=0;i<active.size();++i){
   assert(active[i].bytes[7]==frame+100);
   assert(pool.Return(Key{sizeof(Buffer),i%4,1},active[i],sizeof(Buffer),true,destroy));
   assert(!active[i].handle);
  }
  assert(pool.RetainedBytes()<=512u*1024u*1024u&&pool.Count()<=(wide?1024:64));
 }
 assert(!pool.SetEmptyEntryLimit(2048));
 pool.Clear(destroy);assert(created==destroyed&&!pool.RetainedBytes()&&!pool.Count());
 assert(!pool.SetEmptyEntryLimit(1024)); // A prior lookup forbids live reconfiguration.
 return created;
}
int main(){auto old=run(false),wide=run(true);assert(old>13000&&wide==768);}
''')

    def test_preference_never_overrides_compatibility_and_ordinary_best_fit_survives(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+HEADER.as_posix()+'"\n'+r'''
#include <array>
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){using K=std::array<uint64_t,3>;struct R{unsigned id{};};
 Gen5RetiredResourcePool<K,R> p(1024,64);auto destroy=[](R&r){r={};};
 R large{1},small{2},wrong{3},out{};
 assert(p.Return(K{100,1,1},large,100,true,destroy));
 assert(p.Return(K{40,1,1},small,40,true,destroy));
 assert(p.Return(K{30,2,1},wrong,30,true,destroy));
 auto fits=[](const K&k){return k[0]>=30&&k[1]==1&&k[2]==1;};
 assert(p.TakeCompatibleUntil(fits,[](const K&k){return k[0]==30;},out)&&out.id==2);
 destroy(out);assert(p.TakeCompatible(fits,out)&&out.id==1);destroy(out);
 assert(!p.TakeCompatible(fits,out)&&!out.id);p.Clear(destroy);
}
''')

    def test_index_stays_consistent_through_eviction_mixed_lookup_and_moves(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+HEADER.as_posix()+'"\n'+r'''
#include <cassert>
#include <map>
#include <random>
using namespace Lsx4::Ps5Desktop;
using K=std::array<uint64_t,3>;struct R{unsigned id{};};
int main(){
 Gen5RetiredResourcePool<K,R> pool(4000,64);assert(pool.SetEmptyEntryLimit(128));
 std::map<unsigned,K> live;std::mt19937 rng(246173);unsigned next{};
 auto destroy=[&](R&r){assert(r.id&&live.erase(r.id)==1);r={};};
 auto check=[&](auto&p){size_t bytes{};for(auto&[id,k]:live)bytes+=k[0];
  assert(p.Count()==live.size()&&p.RetainedBytes()==bytes&&bytes<=4000&&p.Count()<=128);};
 for(unsigned step=0;step<10000;++step){
  K key{1+rng()%120, rng()%4, rng()%2};R out{};
  if(step%3==0){
   unsigned smallest=UINT32_MAX;
   for(auto&[id,k]:live)if(k[0]>=key[0]&&k[1]==key[1]&&k[2]==key[2])
    smallest=static_cast<unsigned>(std::min<uint64_t>(smallest,k[0]));
   bool found=pool.TakeBufferShape(key,out);assert(found==(smallest!=UINT32_MAX));
   if(found){assert(live.at(out.id)[0]==smallest);destroy(out);}
  }else if(step%3==1){
   bool exists=false;for(auto&[id,k]:live)exists|=k==key;
   assert(pool.Take(key,out)==exists);if(out.id){assert(live.at(out.id)==key);destroy(out);}
  }else{
   R incoming{++next};live.emplace(incoming.id,key);
   assert(pool.Return(key,incoming,key[0],true,destroy)&&!incoming.id);
  }
  check(pool);
  if(step%211==0){pool.SetBudget(1500,destroy);check(pool);pool.SetBudget(4000,destroy);}
 }
 // std::list and map iterator ownership must transfer together, without aliasing.
 auto moved=std::move(pool);check(moved);
 Gen5RetiredResourcePool<K,R> assigned;assigned=std::move(moved);check(assigned);
 for(auto i=live.begin();i!=live.end();){K key=i->second;R out{};
  assert(assigned.TakeBufferShape(key,out));destroy(out);i=live.begin();check(assigned);}
 assigned.Clear(destroy);assert(live.empty()&&!assigned.Count());
}
''')

    def test_allocation_failure_keeps_external_owner_and_leaves_no_index_node(self):
        self.execute(r'''
#include <cstdlib>
#include <new>
static int failNth=-1;
void* operator new(std::size_t n){if(failNth==0){failNth=-1;throw std::bad_alloc();}
 if(failNth>0)--failNth;if(auto*p=std::malloc(n?n:1))return p;throw std::bad_alloc();}
void operator delete(void*p) noexcept{std::free(p);}
void operator delete(void*p,std::size_t) noexcept{std::free(p);}
#define LSX4_PS5_DESKTOP_PATH 1
'''+'#include "'+HEADER.as_posix()+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){using K=std::array<uint64_t,3>;struct R{unsigned id{};};
 Gen5RetiredResourcePool<K,R> pool(4096,64);assert(pool.SetEmptyEntryLimit(1024));
 unsigned destroyed{};auto destroy=[&](R&r){assert(r.id);++destroyed;r={};};
 K key{64,1,1};R out{};
 for(int failure=0;failure<2;++failure){R incoming{1};failNth=failure;
  assert(!pool.Return(key,incoming,64,true,destroy));failNth=-1;
  assert(incoming.id==1&&!destroyed&&!pool.Count()&&!pool.RetainedBytes());
  assert(!pool.TakeBufferShape(key,out)&&!out.id);
  assert(pool.Return(key,incoming,64,true,destroy)&&!incoming.id);
  assert(pool.TakeBufferShape(key,out)&&out.id==1);destroy(out);
  destroyed=0;
 }
 R a{2},b{3};assert(pool.Return(key,a,64,true,destroy));
 failNth=1;assert(!pool.Return(K{128,1,1},b,128,true,destroy));failNth=-1;
 assert(b.id==3&&pool.Count()==1&&pool.RetainedBytes()==64);
 assert(pool.TakeBufferShape(key,out)&&out.id==2);destroy(out);destroy(b);
 pool.Clear(destroy);assert(destroyed==2);
}
''')

    def test_scope_restart_qualification_and_original_transfer_contracts(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        refresh=support.block(text,'void RefreshGen5ResidentDiagnostics(Presenter& presenter) {')
        gate=refresh[refresh.index('presenter.frame_buffer_recycler='):refresh.index('presenter.frame_queue_policy =')]
        self.assertIn('frame_budget.Qualified()',gate)
        self.assertIn('presenter.draw_resource_recycling',gate)
        self.assertIn('Ps5TitleScopedDiagnosticEnabled("diag-ps5-frame-buffer-recycler-scoped")',gate)
        self.assertIn('SetEmptyEntryLimit(1024u)',gate)
        self.assertLess(refresh.index('if (!presenter.queued_output_flow_checked'),refresh.index('SetEmptyEntryLimit'))
        draw=support.block(text,'bool ExecuteVulkanGen5Graphics(')
        self.assertIn('return candidate[0]>=requested_size && candidate[1]==usage && candidate[2]==prefer_cached;',draw)
        self.assertIn('buffer.size=requested_size; // Descriptor ranges never expose a previous larger payload.',draw)
        self.assertIn('return initialize(); // Full initialization/admission on EVERY checkout.',draw)
        self.assertIn('static_cast<std::size_t>(buffer.allocation_bytes),pool_resources_retired,destroy_buffer_raw',draw)


if __name__=='__main__':unittest.main()
