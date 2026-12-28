from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]


class UnchangedDepthEpoch(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_all_real_planes_need_exact_current_original_tickets(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "' +
            (ROOT/'src/executor/ps5_desktop/gen5_unchanged_depth_epoch.h').as_posix() + '"\n' + r'''
#include <array>
#include <cassert>
using namespace Lsx4::Ps5Desktop;
struct Ticket {uint64_t address{},bytes{},version{7}; bool valid{true};
 explicit operator bool()const{return valid;}};
struct Creation {bool admitted{true};uint64_t generation{8};};
struct Depth {uint64_t image{1},memory{2},view{3};size_t allocation_bytes{4096};Creation sampled_creation;};
struct Pending {bool active{true},stale{},depth{true},readonly_depth_input{};
 unsigned device{4},width{64},height{64},depth_aspect{6};Depth depth_image;
 std::array<bool,2>depth_publish{};
 std::array<uint64_t,2>depth_addresses{0x10000,0x20000};
 std::array<size_t,2>depth_guest_sizes{16384,4096};
 uint64_t htile_address{0x30000};size_t htile_bytes{256};};
int main(){
 Pending p;std::array<Ticket,3>t{{{0x10000,16384},{0x20000,4096},{0x30000,256}}};
 unsigned checks{};
 auto validate=[&](const Ticket&x){++checks;return x.version==7;};
 auto retain=[&](const Pending&q,const auto&ts){return Gen5CanRetainUnchangedDepthEpoch(q,4u,8,ts,validate);};
 assert(retain(p,t)&&checks==3);
 // Each plane, including the last metadata plane, is independently required.
 for(unsigned plane=0;plane<3;++plane)for(unsigned cause=0;cause<4;++cause){
  auto q=t;
  if(cause==0)q[plane].valid=false;
  if(cause==1)q[plane].address++;
  if(cause==2)q[plane].bytes--;
  if(cause==3)q[plane].version++; // CPU edit, escape, remap or replaced producer.
  assert(!retain(p,q));
 }
 for(unsigned cause=0;cause<18;++cause){auto q=p;
  switch(cause){case 0:q.active=false;break;case 1:q.stale=true;break;
   case 2:q.depth=false;break;case 3:q.readonly_depth_input=true;break;
   case 4:q.device++;break;case 5:q.width=0;break;case 6:q.height=0;break;
   case 7:q.depth_aspect=0;break;case 8:q.depth_image.image=0;break;
   case 9:q.depth_image.memory=0;break;case 10:q.depth_image.view=0;break;
   case 11:q.depth_image.allocation_bytes=0;break;
   case 12:q.depth_image.sampled_creation.admitted=false;break;
   case 13:q.depth_image.sampled_creation.generation++;break;
   case 14:q.depth_publish[0]=true;break;case 15:q.depth_publish[1]=true;break;
   case 16:q.depth_addresses[0]=UINT64_MAX-10;break;
   case 17:q.htile_address=0;break;}
  assert(!retain(q,t));
 }
 // First, unpublished attachment and a missing sibling are never certified.
 auto first=t;for(auto&v:first)v.valid=false;assert(!retain(p,first));
 auto q=p;auto single=t;q.htile_address=q.htile_bytes=0;single[2].valid=false;
 assert(retain(q,single));
 q.depth_addresses[1]=q.depth_guest_sizes[1]=0;single[1].valid=false;
 assert(retain(q,single)); // Truly absent sibling is legal.
 assert(!retain(q,t)); // Extra, stale sibling is not legal.
 q.depth_addresses[0]=q.depth_guest_sizes[0]=0;single[0].valid=false;
 assert(!retain(q,single)); // Empty evidence is not authority.
 assert(p.depth_image.image==1&&p.depth_guest_sizes[1]==4096&&t[2].version==7);
}
''')

    def test_actual_adapter_keeps_real_submission_and_ownership_checks(self):
        source = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        function = support.block(source, 'Gen5DeferOutputResult TryQueueGen5PendingOutputs(')
        for token in ('Gen5CanRetainUnchangedDepthEpoch(', 'pending.mask && current_depth',
                      'current_depth(context, ticket)', 'ResolveVulkanGen5InheritPrivateProducer',
                      'const auto armed = commit(', 'cohort->early_submission.TrySubmitFinal',
                      'fork.NoteNativeAttempt(prepared)', 'if (unchanged_depth_epoch)',
                      'pending.dirty = false', 'DropGen5PendingColorsLocked(presenter)'):
            self.assertIn(token, function)


        decision = function[function.index('const auto current_depth'):function.index('const auto inherit')]
        for forbidden in ('TransferCommitted', 'PublishAccepted', 'fork.Take', ' = tickets', 'depth_image ='):
            self.assertNotIn(forbidden, decision)
        writes = source[source.index('bool written=plane==0?depth_attachment.depth_write:'):]
        writes = writes[:writes.index('depth_target.pending_adopted=true;')]
        for token in ('Gen5StencilFaceMayWrite(depth_attachment.front)',
                      'Gen5StencilFaceMayWrite(depth_attachment.back)',
                      '!adopt_depth', 'depth_htile.clear_depth', 'depth_htile.clear_stencil',
                      'depth_bytes[plane]&&(written||materialized)'):
            self.assertIn(token, writes)


if __name__ == '__main__':
    unittest.main()
