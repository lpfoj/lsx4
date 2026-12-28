from pathlib import Path
import unittest
from tests import test_ps5_retired_secondary_commands_execution as secondary
from tests import test_ps5_tile_pass_batch_execution as tile
from tests import test_exact_snapshot_retry_execution as extract

ROOT=Path(__file__).resolve().parents[1]

class RetiredPrimary(unittest.TestCase):
    execute=secondary.RetiredSecondary.execute

    def test_actual_primary_rerecording_and_secondary_types_remain_separate(self):
        self.execute(tile.PREAMBLE+'\n#include "gen5_retired_secondary_commands.h"\n'+r'''
#include <type_traits>
int main(){
 using P=Gen5RetiredPrimaryCommands;using S=Gen5RetiredSecondaryCommands;
 static_assert(!std::is_same_v<P::Resource,S::Resource>);
 static_assert(P::CommandLevel==VK_COMMAND_BUFFER_LEVEL_PRIMARY);
 auto device=h<VkDevice>(1);auto pool=h<VkCommandPool>(2);P cache;
 auto draw=Draw(0);auto command=std::exchange(draw.standalone,{});draw.lazy=true;
 Fixture fixture;draw.framebuffer={};draw.attachment_count=2;
 std::copy(fixture.views.begin(),fixture.views.end(),draw.attachment_views.begin());
 P::Resource r{device,pool,9,command},out;
 auto destroy=[&](auto& v){vkFreeCommandBuffers(v.device,v.pool,1,&v.command);v={};};
 unsigned resets{};
 auto reset=[&](const auto& v){
  assert(!Driver::busy.contains(v.command));++resets;
  // Vulkan allows secondary reset to invalidate a retired primary. This reset
  // discards every old child reference BEFORE recording the new primary.
  Driver::children.erase(v.command);return true;
 };
 for(unsigned n=0;n<8;++n){auto proof=Gen5CommandRetirementProof{true,true,true,false,false};
  if(n==0)proof.submitted=false;if(n==1)proof.retired=false;if(n==2)proof.operation_succeeded=false;
  if(n==3)proof.queued_owner=true;if(n==4)proof.permanently_failed=true;
  assert(!cache.Return(n!=5,device,n==6?h<VkCommandPool>(4):pool,n==7?10:9,r,proof));
  assert(r.command==command&&!cache.Count());
 }
 Driver::busy.insert(command);
 assert(!cache.Return(true,device,pool,9,r,{true,false,true,false,false}));
 Driver::busy.erase(command);
 assert(cache.Return(true,device,pool,9,r,{true,true,true,false,false}));
 auto allocations=Driver::allocs;
 assert(cache.Take(true,device,pool,9,false,out,reset,destroy));
 assert(out.command==command&&resets==1&&Driver::allocs==allocations);
 const std::array children{draw.secondary};
 assert(RecordGen5TilePass(g_driver_dispatch,Driver::Execute,out.command,draw,children,device));
 assert(Driver::children[out.command]==std::vector<VkCommandBuffer>{draw.secondary});
 assert(cache.Return(true,device,pool,9,out,{true,true,true,false,false}));
 cache.Close(destroy);FreeGen5TilePassDraw(g_driver_dispatch,device,pool,draw);
 assert(Driver::live.empty());
}
''',preamble='')

    def test_actual_ledger_requires_every_draws_original_successful_retirement(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        clear=extract.block(text,'void ClearGen5DeferredDrawsAfterRetirement(Presenter& presenter) {')
        self.assertIn('!presenter.deferred_draws.empty()',clear)
        self.assertIn('std::all_of(presenter.deferred_draws.begin()',clear)
        self.assertIn('return draw.submitted && draw.shared_retired_success;',clear)
        self.assertIn('wrappers_retired,false,presenter.permanently_failed',clear)
        self.assertLess(clear.index('retired_tile_wrappers.Return('),clear.index('retired_secondary_commands.Return('))
        expand=extract.block(text,'Gen5TilePassExpansion ExpandGen5DrawCommands(')
        self.assertLess(expand.index('retired_tile_wrappers.Take('),expand.index('RecordGen5TilePass('))
        self.assertIn('if(presenter.permanently_failed)return VkCommandBuffer{};',expand)
        close=extract.block(text,'void DestroyPresenter(')
        self.assertLess(close.index('retired_tile_wrappers.Close('),close.index('RetireQueuedGen5BeforeBoundary('))

if __name__=='__main__':unittest.main()
