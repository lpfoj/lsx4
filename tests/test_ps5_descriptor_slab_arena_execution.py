"""Fresh descriptor sets, bounded pools and actual native fence ownership."""
import unittest
from tests import test_ps5_native_submission_batch_execution as native

FIXTURE=native.PREAMBLE+r'''
#include "gen5_descriptor_slab_arena.h"
#include <set>
using Arena=Gen5DescriptorSlabArena<unsigned,unsigned,1>;
struct Driver {
 unsigned creates{},resets{},destroys{},allocations{},next=10;
 bool creation=true,allocation=true,reset_ok=true;
 std::set<unsigned>live;
 bool Create(unsigned& pool){if(!creation)return false;pool=next++;live.insert(pool);++creates;return true;}
 bool Reset(unsigned pool){assert(live.contains(pool));++resets;return reset_ok;}
 bool Allocate(unsigned pool){assert(live.contains(pool));++allocations;return allocation;}
 void Destroy(unsigned device,unsigned pool){assert(device&&live.erase(pool));++destroys;}
 bool Get(Arena& arena,Arena::Pin& out,unsigned sets=2,
          std::array<uint32_t,4>counts={1,0,1,2},unsigned device=1,uint64_t generation=1){
  return arena.Commit(device,generation,sets,counts,out,
   [&](unsigned&p){return Create(p);},[&](unsigned p){return Reset(p);},
   [&](unsigned p){return Allocate(p);},[this](unsigned d,unsigned p)noexcept{Destroy(d,p);});}
};
'''

class DescriptorSlabArena(unittest.TestCase):
    def execute(self,body):native.NativeSubmissionBatch.execute(self,body,FIXTURE)

    def test_whole_slab_has_new_sets_no_per_draw_reset_and_pinned_exhaustion_falls_back(self):
        self.execute(r'''
int main(){Driver d;Arena a;Arena::Pin first;assert(d.Get(a,first));
 for(unsigned i=1;i<512;++i){Arena::Pin draw;assert(d.Get(a,draw));assert(draw->pool==first->pool);}
 assert(d.creates==1&&d.allocations==512&&!d.resets&&!d.destroys);
 Arena::Pin refused;assert(!d.Get(a,refused)&&!refused&&!d.resets);
 first.reset();assert(d.Get(a,refused)&&d.resets==1&&d.creates==1);
 assert(a.stats.allocations==513&&a.stats.refusals==1);
 refused.reset();a.Clear();assert(d.destroys==1&&d.live.empty());}
''')

    def test_real_unsignaled_native_fence_keeps_pool_unreset_until_completed_owner_releases(self):
        self.execute(r'''
int main(){Driver d;Arena arena;Arena::Pin pin;
 assert(d.Get(arena,pin,2,{8192,0,0,0}));
 auto s=std::make_shared<State>();s->complete=false;std::mutex mutex;
 Queue queue(std::chrono::milliseconds(1000));auto work=prepare(s,mutex);
 auto producer=work.resolution.Producer();const std::array commands{handle<VkCommandBuffer>(11)};
 assert(queue.Enqueue(work.native,work.resolution,commands));
 auto queued_pin=std::move(pin);Arena::Pin next;
 assert(!producer->CanReleaseResources()&&!d.Get(arena,next)&&!d.resets);
 queue.Flush();assert(s->submits==1&&!producer->CanReleaseResources());
 assert(!d.Get(arena,next)&&!d.resets&&!d.destroys);
 s->complete=true;assert(producer->AwaitRetirement());queued_pin.reset();
 assert(d.Get(arena,next)&&d.resets==1&&d.creates==1);
 next.reset();arena.Clear();queue.Close();assert(d.destroys==1);}
''')

    def test_clear_and_generation_change_do_not_destroy_or_reuse_old_pending_pool(self):
        self.execute(r'''
int main(){Driver d;Arena a;Arena::Pin old,fresh;assert(d.Get(a,old));auto pool=old->pool;
 assert(!d.Get(a,fresh,2,{1,0,1,2},2,2)&&!fresh&&!d.resets&&!d.destroys);
 a.Clear();assert(!d.destroys&&d.Get(a,fresh,2,{1,0,1,2},2,2));
 assert(fresh->pool!=pool&&old->device==1&&old->generation==1);
 old.reset();assert(d.destroys==1);fresh.reset();a.Clear();assert(d.destroys==2);}
''')

    def test_failures_never_publish_a_pin_or_accept_old_bindings(self):
        self.execute(r'''
int main(){Driver d;Arena a;Arena::Pin pin;d.creation=false;
 assert(!d.Get(a,pin)&&!pin&&!d.creates);d.creation=true;d.allocation=false;
 assert(!d.Get(a,pin)&&!pin&&d.creates==1&&!d.destroys);
 d.allocation=true;d.reset_ok=false;assert(d.Get(a,pin));
 assert(d.creates==2&&d.destroys==1&&d.resets==1);
 assert(!d.Get(a,pin)&&pin);pin.reset();a.Clear();assert(d.live.empty());}
''')

    def test_all_descriptor_type_and_set_budgets_are_enforced(self):
        self.execute(r'''
int main(){for(unsigned type=0;type<4;++type){Driver d;Arena a;Arena::Pin pin;
 std::array<uint32_t,4>counts{};counts[type]=Arena::DescriptorCapacity[type]+1;
 assert(!d.Get(a,pin,1,counts)&&!d.creates);counts[type]=Arena::DescriptorCapacity[type];
 assert(!d.Get(a,pin,3,counts)&&!d.creates);assert(d.Get(a,pin,1,counts));
 Arena::Pin next;assert(!d.Get(a,next,1,counts)&&!d.resets);pin.reset();
 assert(d.Get(a,next,1,counts)&&d.resets==1);next.reset();a.Clear();}}
''')

if __name__=='__main__':unittest.main()
