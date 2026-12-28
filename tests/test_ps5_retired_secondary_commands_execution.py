from pathlib import Path
import unittest
from tests import test_ps5_graphics_pipeline_bundle_cache_execution as vk
from tests import test_ps5_tile_pass_batch_execution as tile
from tests import test_exact_snapshot_retry_execution as extract

ROOT=Path(__file__).resolve().parents[1]

class RetiredSecondary(unittest.TestCase):
    execute=vk.GraphicsPipelineBundleCache.execute

    def test_actual_recording_recycles_only_retired_and_resets_individual_command(self):
        code=tile.PREAMBLE+'\n#include "gen5_retired_secondary_commands.h"\n'+r'''
int main(){
 auto device=h<VkDevice>(1);auto pool=h<VkCommandPool>(2);
 Gen5RetiredSecondaryCommands cache;using R=Gen5RetiredSecondaryCommands::Resource;
 unsigned resets{},destroys{};bool reset_ok=true;
 auto reset=[&](const R&r){assert(!Driver::busy.contains(r.command));++resets;return reset_ok;};
 auto destroy=[&](R&r){assert(!Driver::busy.contains(r.command));++destroys;vkFreeCommandBuffers(r.device,r.pool,1,&r.command);r={};};
 auto d=Draw(0);auto original=d.secondary;
 // In real cleanup, parent wrappers/standalone are freed before child caching.
 vkFreeCommandBuffers(device,pool,1,&d.standalone);d.standalone={};
 R resource{device,pool,9,d.secondary},out;
 for(unsigned mode=0;mode<8;++mode){auto proof=Gen5CommandRetirementProof{true,true,true,false,false};
  if(mode==0)proof.submitted=false;if(mode==1)proof.retired=false;if(mode==2)proof.operation_succeeded=false;
  if(mode==3)proof.queued_owner=true;if(mode==4)proof.permanently_failed=true;
  assert(!cache.Return(mode!=5,mode==6?h<VkDevice>(3):device,pool,mode==7?10:9,resource,proof));
  assert(resource.command==original&&cache.Count()==0);
 }
 Driver::busy.insert(original);
 assert(!cache.Return(true,device,pool,9,resource,{true,false,true,false,false}));
 assert(!cache.Take(true,device,pool,9,false,out,reset,destroy)&&!resets);
 Driver::busy.erase(original);
 assert(cache.Return(true,device,pool,9,resource,{true,true,true,false,false}));d.secondary={};
 assert(cache.Count()==1&&!resource.command);
 assert(!cache.Take(false,device,pool,9,false,out,reset,destroy));
 assert(!cache.Take(true,device,pool,10,false,out,reset,destroy));
 assert(!cache.Take(true,device,pool,9,true,out,reset,destroy));assert(!resets);
 auto take=[&](VkDevice a,VkCommandPool b){assert(cache.Take(true,a,b,9,false,out,reset,destroy));return std::exchange(out.command,{});};
 Gen5TilePassDraw reused;Fixture f;reused.key=f.Key();reused.pass=h<VkRenderPass>(20);reused.width=960;reused.height=540;
 reused.lazy=true;reused.attachment_count=2;std::copy(f.views.begin(),f.views.end(),reused.attachment_views.begin());
 auto old_allocs=Driver::allocs;
 assert(BeginGen5TilePassDraw(g_driver_dispatch,device,pool,reused,take));
 assert(Driver::allocs==old_allocs&&resets==1&&reused.secondary==original&&!cache.Count());
 assert(Driver::vkEndCommandBuffer(reused.secondary)==VK_SUCCESS);
 R again{device,pool,9,reused.secondary};assert(cache.Return(true,device,pool,9,again,{true,true,true,false,false}));reused.secondary={};
 reset_ok=false;out={};assert(!cache.Take(true,device,pool,9,false,out,reset,destroy));
 assert(destroys==1&&!cache.Count()&&cache.stats.reset_failures==1);
 FreeGen5TilePassDraw(g_driver_dispatch,device,pool,reused);
 cache.Close(destroy);assert(!cache.Take(true,device,pool,9,false,out,reset,destroy));
 assert(Driver::live.empty());
}
'''
        self.execute(code,preamble='')

    def test_fixed_capacity_close_and_begin_failure_keep_original_owned_free(self):
        self.execute(tile.PREAMBLE+'\n#include "gen5_retired_secondary_commands.h"\n'+r'''
int main(){
 using C=Gen5RetiredSecondaryCommands;using R=C::Resource;C c;
 auto dev=h<VkDevice>(1);auto pool=h<VkCommandPool>(2);unsigned resets{},destroyed{};
 auto destroy=[&](R&r){++destroyed;vkFreeCommandBuffers(r.device,r.pool,1,&r.command);r={};};
 for(unsigned i=0;i<C::Capacity+1;++i){VkCommandBuffer cmd{};
  VkCommandBufferAllocateInfo info{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,nullptr,pool,VK_COMMAND_BUFFER_LEVEL_SECONDARY,1};
  assert(vkAllocateCommandBuffers(dev,&info,&cmd)==VK_SUCCESS);R r{dev,pool,9,cmd};
  if(i<C::Capacity)assert(c.Return(true,dev,pool,9,r,{true,true,true,false,false}));
  else {assert(!c.Return(true,dev,pool,9,r,{true,true,true,false,false}));destroy(r);}
 }
 assert(c.Count()==C::Capacity);
 auto take=[&](VkDevice d,VkCommandPool p){R out;assert(c.Take(true,d,p,9,false,out,[&](auto&){++resets;return true;},destroy));return out.command;};
 Gen5TilePassDraw draw;Fixture f;draw.key=f.Key();draw.pass=h<VkRenderPass>(4);draw.framebuffer=h<VkFramebuffer>(5);draw.width=960;draw.height=540;
 Driver::fail_begin=Driver::begins+1;
 assert(!BeginGen5TilePassDraw(g_driver_dispatch,dev,pool,draw,take));
 assert(!draw.secondary&&!draw.standalone&&resets==1&&c.Count()==C::Capacity-1);
 Driver::fail_begin=0;c.Close(destroy);assert(c.Count()==0&&Driver::live.empty());
 VkCommandBuffer cmd{};VkCommandBufferAllocateInfo info{VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO,nullptr,pool,VK_COMMAND_BUFFER_LEVEL_SECONDARY,1};
 assert(vkAllocateCommandBuffers(dev,&info,&cmd)==VK_SUCCESS);R late{dev,pool,9,cmd};
 assert(!c.Return(true,dev,pool,9,late,{true,true,true,false,false}));destroy(late);
 C moved=std::move(c);assert(!moved.Count()&&!c.Count());
 assert(Driver::live.empty());
}
''',preamble='')

    def test_original_real_retirement_and_parent_release_order_is_preserved(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        clear=extract.block(text,'void ClearGen5DeferredDrawsAfterRetirement(Presenter& presenter) {')
        self.assertLess(clear.index('presenter.tile_wrapper_count'),clear.index('retired_secondary_commands.Return('))
        self.assertLess(clear.index('if(draw.tile_pass.standalone)'),clear.index('retired_secondary_commands.Return('))
        self.assertIn('draw.submitted,draw.shared_retired_success',clear)
        self.assertIn('draw.tile_pass.key[0]',clear)
        self.assertLess(clear.index('retired_secondary_commands.Return('),clear.index('FreeGen5TilePassDraw('))
        close=extract.block(text,'void DestroyPresenter(')
        self.assertLess(close.index('retired_secondary_commands.Close('),close.index('RetireQueuedGen5BeforeBoundary('))

if __name__=='__main__':unittest.main()
