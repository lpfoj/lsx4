"""Execute first-draw admission and the real render-pass expansion adapter."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_tile_pass_batch_execution as tile

ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp'
PREAMBLE=tile.PREAMBLE+'\n#include "gen5_fresh_tile_owner.h"\n'+r'''
struct Image {
 uint64_t image=1,memory=2,view=3;
 size_t linear_size=960*540*4,guest_size=960*544*4,element_bytes=4;
 bool pending_adopted=false;
};
'''

class FreshTileOwner(unittest.TestCase):
    execute=tile.TilePassBatch.execute

    def test_actual_color_policy_scope_and_exclusive_allocation_required(self):
        self.execute(r'''
int main(){std::array<Image,8> images{};
 auto select=[&](bool scope=true,bool deferred=true,bool adopted=false,bool depth_only=false,bool stale=false,unsigned count=1,unsigned mask=1){
  return Gen5HasFreshTileColorOwner(scope,deferred,adopted,depth_only,stale,count,mask,images);};
 assert(select());
 assert(!select(false)&&!select(true,false)&&!select(true,true,true)&&!select(true,true,false,true)&&!select(true,true,false,false,true));
 assert(!select(true,true,false,false,false,0)&&!select(true,true,false,false,false,9));
 assert(!select(true,true,false,false,false,1,0)&&!select(true,true,false,false,false,1,2));
 for(unsigned slot=0;slot<8;++slot){
  assert(select(true,true,false,false,false,8,255));
  auto original=images[slot];
  images[slot].image=0;assert(!select(true,true,false,false,false,8,255));images[slot]=original;
  images[slot].memory=0;assert(!select(true,true,false,false,false,8,255));images[slot]=original;
  images[slot].view=0;assert(!select(true,true,false,false,false,8,255));images[slot]=original;
  images[slot].linear_size=0;assert(!select(true,true,false,false,false,8,255));images[slot]=original;
  images[slot].guest_size=0;assert(!select(true,true,false,false,false,8,255));images[slot]=original;
  images[slot].element_bytes=0;assert(!select(true,true,false,false,false,8,255));images[slot]=original;
  images[slot].pending_adopted=true;assert(!select(true,true,false,false,false,8,255));images[slot]=original;
 }
 // Unselected holes have no allocation obligation or invented attachment.
 images[1]={0,0,0,0,0,0,false};assert(select(true,true,false,false,false,8,1));
}
''',PREAMBLE)

    def test_new_depth_cannot_admit_borrowed_or_non_owned_allocations(self):
        self.execute(r'''
int main(){Image image;
 for(unsigned m=0;m<8;++m)
  assert(Gen5HasFreshTileDepthOwner(m&1,m&2,m&4,image)==((m&3)==3&&!(m&4)));
 image.pending_adopted=true;assert(!Gen5HasFreshTileDepthOwner(true,true,false,image));image.pending_adopted=false;
 auto original=image;
 image.image=0;assert(!Gen5HasFreshTileDepthOwner(true,true,false,image));image=original;
 image.memory=0;assert(!Gen5HasFreshTileDepthOwner(true,true,false,image));image=original;
 image.view=0;assert(!Gen5HasFreshTileDepthOwner(true,true,false,image));
}
''',PREAMBLE)

    def test_first_preparation_and_original_owners_survive_grouping_and_failure(self):
        adapter=support.block(SOURCE.read_text(),'Gen5TilePassExpansion ExpandGen5DrawCommands(')
        self.execute(adapter+r'''
int main(){for(unsigned failure=0;failure<3;++failure){Presenter p;std::array<Image,8> images{};
 assert(Gen5HasFreshTileColorOwner(true,true,false,false,false,1,1,images));
 for(unsigned i=0;i<4;++i)p.deferred_draws.push_back({h<VkCommandBuffer>(10+i),Draw(i)});
 // Both first and adopted draws use the SAME real attachment key. First prep
 // includes initialization, and stays before the merged raster, never dropped.
 const std::array logical{h<VkCommandBuffer>(10),h<VkCommandBuffer>(11),h<VkCommandBuffer>(12),h<VkCommandBuffer>(13)};
 if(failure==1)Driver::fail_alloc=Driver::allocs+1;
 if(failure==2)p.deferred_draws[2].tile_pass.shader_order_prefix=true;
 auto out=ExpandGen5DrawCommands(p,logical);assert(out.valid);
 if(failure==0){assert(out.count==5&&p.tile_batch_groups==1&&p.tile_batch_draws==4);
  for(unsigned i=0;i<4;++i)assert(out.commands[i]==logical[i]);
  assert(Driver::children[out.commands[4]].size()==4);
 }else if(failure==1){assert(out.count==8&&!p.tile_batch_groups);
  for(unsigned i=0;i<4;++i){assert(out.commands[2*i]==logical[i]);assert(out.commands[2*i+1]==p.deferred_draws[i].tile_pass.standalone);}
 }else{assert(out.count==6&&p.tile_batch_groups==2);
  assert(out.commands[0]==logical[0]&&out.commands[1]==logical[1]&&out.commands[3]==logical[2]&&out.commands[4]==logical[3]);}
 // Submission refusal and successful submission both leave all owners alive.
 for(auto& d:p.deferred_draws)Driver::busy.insert(d.tile_pass.secondary);
 assert(Driver::live.size()>=8);Driver::busy.clear();
 for(size_t i=0;i<p.tile_wrapper_count;++i)vkFreeCommandBuffers(p.device,p.command_pool,1,&p.tile_wrappers[i]);
 for(auto& d:p.deferred_draws)FreeGen5TilePassDraw(g_driver_dispatch,p.device,p.command_pool,d.tile_pass);
 assert(Driver::live.empty());Driver::fail_alloc=0;
}}
''',PREAMBLE)

    def test_both_recording_routes_and_original_commit_before_submission(self):
        text=support.block(SOURCE.read_text(),'bool ExecuteVulkanGen5Graphics(')
        observation=text.index('if (stage_account.Receipt() && presenter.tile_admission_audit.total')
        creation=text.index('result = prepare_pipeline_bundle || lazy_tile_objects',observation)
        recording=text[:observation]+text[creation:]
        self.assertEqual(recording.count('(presenter.reference_combat_flow && depth_only_flow && adopt_depth) || fresh_tile_color_owner'),2)
        self.assertEqual(recording.count('(presenter.readonly_depth_tile_pass && readonly_depth_borrow)) || fresh_tile_depth_owner'),2)
        policy=text[text.index('const bool fresh_tile_color_owner'):text.index('lazy_tile_objects = presenter.resident_attachment_flow')]
        self.assertIn('presenter.reference_combat_flow && presenter.resident_attachment_flow',policy)
        self.assertIn('defer_colors, adopt_colors, depth_only_flow, pending_colors.stale',policy)
        self.assertIn('fresh_tile_color_owner, defer_depth, readonly_depth_borrow, depth_target',policy)
        enqueue=support.block(SOURCE.read_text(),'VkResult SubmitGen5DeferredDraw(')
        self.assertNotIn('vkQueueSubmit',enqueue)
        commit=text.index('pending_colors.active=true;pending_colors.dirty=true;')
        prefix=text.index('result = SubmitGen5DeferredDrawPrefix',commit)
        self.assertLess(text.index('pending_colors.slots[slot]=',commit),prefix)
        self.assertLess(text.index('pending_colors.depth_image={',commit),prefix)
        self.assertIn('MakeGen5TilePassKey(',text)
        self.assertIn('Gen5CanDeferDrawRetirement(',text)

if __name__=='__main__':unittest.main()
