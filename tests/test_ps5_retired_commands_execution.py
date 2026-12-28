"""Execute the actual retired-command policy and presenter acquire/release."""
from pathlib import Path
import unittest

from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / 'src/executor/ps5_desktop/gen5_retired_command_cache.h'
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'


class RetiredCommands(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_exhaustive_return_proof_exact_owner_and_exclusive_checkout(self):
        self.execute('#include "' + HEADER.as_posix() + '"\n' + r'''
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
using Cache=Gen5RetiredCommandCache<unsigned,unsigned,unsigned,unsigned>;
int main(){
 Cache cache;unsigned destroyed=0,reset_commands=0,reset_fences=0;
 const auto destroy=[&](auto& r){assert(r.device&&r.pool);++destroyed;r={};};
 const auto rc=[&](const auto&){++reset_commands;return true;};
 const auto rf=[&](const auto&){++reset_fences;return true;};
 // A successful earlier draw, pre-submit cleanup, a failed wait or a queued
 // owner may not stand in for THIS operation's complete retirement witness.
 for(unsigned bits=0;bits<32;++bits){
  Gen5CommandRetirementProof proof{bool(bits&1),bool(bits&2),bool(bits&4),
                                  !bool(bits&8),!bool(bits&16)};
  Cache::Resource r{1,2,3,4};
  assert(cache.Return(true,1u,2u,r,proof,destroy)==(bits==31));
  if(bits==31){assert(!r.command_buffer&&!r.fence);cache.Clear(destroy);}
  else assert(r.command_buffer==3&&r.fence==4);
 }
 assert(cache.stats.returns==1&&destroyed==1);
 const Gen5CommandRetirementProof proof{true,true,true,false,false};
 for(unsigned mode=0;mode<7;++mode){
  Cache::Resource r{1,2,3,4};bool enabled=true;
  unsigned device=1,pool=2;
  if(mode==0)enabled=false;if(mode==1)device=0;if(mode==2)pool=0;
  if(mode==3)device=8;if(mode==4)pool=9;
  if(mode==5)r.command_buffer=0;if(mode==6)r.fence=0;
  const auto before=r;
  assert(!cache.Return(enabled,device,pool,r,proof,destroy));
  assert(r.command_buffer==before.command_buffer&&r.fence==before.fence);
 }
 Cache::Resource r{1,2,7,8};assert(cache.Return(true,1u,2u,r,proof,destroy));
 Cache::Resource out;
 assert(!cache.Take(false,1u,2u,false,out,rc,rf,destroy));
 assert(!cache.Take(true,1u,2u,true,out,rc,rf,destroy));
 assert(!cache.Take(true,0u,2u,false,out,rc,rf,destroy));
 assert(cache.stats.checkouts==0&&cache.Count()==1&&!reset_commands&&!reset_fences);
 assert(!cache.Take(true,8u,2u,false,out,rc,rf,destroy));
 assert(!cache.Take(true,1u,8u,false,out,rc,rf,destroy));
 assert(cache.Count()==1&&!reset_commands);
 assert(cache.Take(true,1u,2u,false,out,rc,rf,destroy));
 assert(out.command_buffer==7&&out.fence==8&&cache.Count()==0);
 assert(cache.stats.hits==1&&reset_commands==1&&reset_fences==1);
 Cache::Resource nested;
 assert(!cache.Take(true,1u,2u,false,nested,rc,rf,destroy));
 assert(!nested.command_buffer&&out.command_buffer==7);
 // Never overwrite an already checked-out owner.
 const auto requests=cache.stats.checkouts;
 assert(!cache.Take(true,1u,2u,false,out,rc,rf,destroy));
 assert(cache.stats.checkouts==requests);
 assert(cache.Return(true,1u,2u,out,proof,destroy));
 assert(!out.command_buffer&&!out.fence);
 cache.Clear(destroy);assert(cache.Count()==0&&destroyed==2);
}
''')

    def test_bounded_eviction_reset_failures_and_allocation_failure(self):
        self.execute('#include "' + HEADER.as_posix() + '"\n' + r'''
#include <cassert>
#include <cstdlib>
#include <new>
bool reject_allocation=false;
void* operator new(std::size_t n){if(reject_allocation){reject_allocation=false;throw std::bad_alloc();}
 if(void* p=std::malloc(n))return p;throw std::bad_alloc();}
void operator delete(void* p)noexcept{std::free(p);}
void operator delete(void* p,std::size_t)noexcept{std::free(p);}
using namespace Lsx4::Ps5Desktop;
using Cache=Gen5RetiredCommandCache<unsigned,unsigned,unsigned,unsigned>;
int main(){
 Cache cache;unsigned deaths=0,command_resets=0,fence_resets=0;
 const auto destroy=[&](auto& r){assert(r.command_buffer&&r.fence);++deaths;r={};};
 const auto rc=[&](const auto&){++command_resets;return true;};
 const auto rf=[&](const auto&){++fence_resets;return true;};
 const Gen5CommandRetirementProof proof{true,true,true,false,false};
 for(unsigned n=1;n<=24;++n){Cache::Resource r{1,2,n,n+100};
  assert(cache.Return(true,1u,2u,r,proof,destroy));assert(cache.Count()<=8);}
 assert(cache.Count()==8&&deaths==16&&cache.stats.returns==24);
 // OOM is a cache miss, retaining the caller's original destruction authority.
 Cache::Resource failed{1,2,99,199};reject_allocation=true;
 assert(!cache.Return(true,1u,2u,failed,proof,destroy));
 assert(failed.command_buffer==99&&cache.stats.returns==24&&cache.Count()==7);
 Cache::Resource out;
 assert(!cache.Take(true,1u,2u,false,out,[](const auto&){return false;},rf,destroy));
 assert(!out.command_buffer&&fence_resets==0&&cache.stats.reset_failures==1);
 assert(!cache.Take(true,1u,2u,false,out,rc,[](const auto&){return false;},destroy));
 assert(!out.command_buffer&&command_resets==1&&cache.stats.reset_failures==2);
 assert(cache.stats.hits==0);
 assert(cache.Take(true,1u,2u,false,out,rc,rf,destroy));
 assert(cache.stats.hits==1);
 for(unsigned n=0;n<2048;++n){
  assert(cache.Return(true,1u,2u,out,proof,destroy));
  assert(cache.Take(true,1u,2u,false,out,rc,rf,destroy));
 }
 assert(cache.stats.hits==2049&&command_resets==2050&&fence_resets==2049);
 destroy(out);cache.Clear(destroy);assert(cache.Count()==0);
}
''')

    def test_actual_presenter_acquire_release_and_queued_failure_paths(self):
        text = SOURCE.read_text()
        helpers = '\n'.join(execution.block(text, name) for name in (
            'void DestroyGen5RetiredCommands(',
            'bool TakeGen5RetiredGraphicsCommands(',
            'void ReleaseGen5GraphicsCommands('))
        gfx = execution.block(text, 'bool ExecuteVulkanGen5Graphics(')
        create = execution.block(gfx, 'if (!TakeGen5RetiredGraphicsCommands(')
        ownership = gfx[gfx.index('owned.command_buffer = std::exchange(command_buffer, {});'):
                        gfx.index('result = SubmitGen5DeferredDraw(presenter, std::move(owned));')]
        completion_start = gfx.index('if (result != VK_SUCCESS) {\n        return fail("gen5 graphics submit/retire"')
        completion_end = gfx.index('pool_resources_retired=!deferred_submission;', completion_start)
        completion = gfx[completion_start:completion_end]
        self.execute('#include "' + HEADER.as_posix() + '"\n' + r'''
#include <cassert>
#include <set>
#include <string>
#include <vector>
using namespace Lsx4::Ps5Desktop;
using VkDevice=unsigned;using VkCommandPool=unsigned;using VkCommandBuffer=unsigned;
using VkFence=unsigned;using VkResult=int;
constexpr int VK_SUCCESS=0,VK_ERROR_DEVICE_LOST=-4,VK_ERROR_OUT_OF_HOST_MEMORY=-1;
constexpr unsigned VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO=1;
constexpr unsigned VK_COMMAND_BUFFER_LEVEL_PRIMARY=1,VK_STRUCTURE_TYPE_FENCE_CREATE_INFO=2;
struct VkCommandBufferAllocateInfo{unsigned type;const void* next;unsigned pool,level,count;};
struct VkFenceCreateInfo{unsigned type;const void* next;unsigned flags;};
using Gen5RetiredCommands=Gen5RetiredCommandCache<VkDevice,VkCommandPool,VkCommandBuffer,VkFence>;
struct Presenter{unsigned device=1,command_pool=2;bool permanently_failed=false;
 Gen5RetiredCommands retired_graphics_commands;};
#define LSX4_MARK_PRESENTER_FAILED(presenter) ((presenter).permanently_failed=true)
std::vector<std::string> trace;std::set<unsigned> pending_commands,pending_fences;
unsigned next_command=10,next_fence=100;int command_reset_result=0,fence_reset_result=0;
int allocate_result=0,create_fence_result=0,last_failure=0;
void vkDestroyFence(unsigned device,unsigned fence,const void*){
 assert(device==1&&!pending_fences.contains(fence));trace.push_back("destroy-fence");}
void vkFreeCommandBuffers(unsigned device,unsigned pool,unsigned count,const unsigned* command){
 assert(device==1&&pool==2&&count==1&&!pending_commands.contains(*command));trace.push_back("free-command");}
int vkResetCommandBuffer(unsigned command,unsigned flags){
 assert(!pending_commands.contains(command)&&flags==0);trace.push_back("reset-command");return command_reset_result;}
int vkResetFences(unsigned device,unsigned count,const unsigned* fence){
 assert(device==1&&count==1&&!pending_fences.contains(*fence));trace.push_back("reset-fence");return fence_reset_result;}
int vkAllocateCommandBuffers(unsigned device,const VkCommandBufferAllocateInfo* info,unsigned* command){
 assert(device==1&&info->pool==2&&info->level==1&&info->count==1);trace.push_back("allocate");
 if(!allocate_result)*command=next_command++;return allocate_result;}
int vkCreateFence(unsigned device,const VkFenceCreateInfo* info,const void*,unsigned* fence){
 assert(device==1&&info->flags==0);trace.push_back("create-fence");
 if(!create_fence_result)*fence=next_fence++;return create_fence_result;}
''' + helpers + r'''
bool acquire(Presenter& presenter,bool reuse_commands,unsigned& command_buffer,unsigned& fence){
 int result=0;const auto fail=[&](const char*,int failure){last_failure=failure;return false;};
''' + create + r'''
 return true;
}
bool completion(int result,bool deferred_submission,bool& commands_submitted_and_retired){
 const auto fail=[&](const char*,int failure){last_failure=failure;return false;};
''' + completion + r'''
 return true;
}
int main(){
 Presenter p;unsigned cb=0,fence=0;
 const auto release=[&](bool enabled,bool retired,bool ok=true,bool queued=false){
  ReleaseGen5GraphicsCommands(p,enabled,1,2,cb,fence,{retired,retired,ok,queued,p.permanently_failed});
  assert(!cb&&!fence);
 };
 assert(acquire(p,false,cb,fence));release(false,true);
 assert((trace==std::vector<std::string>{"allocate","create-fence","destroy-fence","free-command"}));
 assert(p.retired_graphics_commands.stats.checkouts==0);
 trace.clear();assert(acquire(p,true,cb,fence));const auto original_cb=cb,original_fence=fence;
 bool retired=false;assert(completion(0,false,retired)&&retired);release(true,retired);
 assert(p.retired_graphics_commands.Count()==1&&p.retired_graphics_commands.stats.returns==1);
 trace.clear();assert(acquire(p,true,cb,fence));
 assert(cb==original_cb&&fence==original_fence);
 assert((trace==std::vector<std::string>{"reset-command","reset-fence"}));
 // A failed submit or failed operation cannot borrow an earlier proof.
 retired=false;assert(!completion(-1,false,retired)&&!retired);release(true,retired);
 assert(p.retired_graphics_commands.Count()==0);
 assert(acquire(p,true,cb,fence));release(true,true,false);
 assert(p.retired_graphics_commands.Count()==0);
 // Execute the actual ownership transfer; the old queued owner, not cache,
 // retains every referenced handle through its real retirement boundary.
 assert(acquire(p,false,cb,fence));
 auto& command_buffer=cb;bool commands_deferred_owner=false;
 struct Owned{unsigned command_buffer{},fence{};}owned;
''' + ownership + r'''
 assert(commands_deferred_owner&&!cb&&!fence);
 pending_commands.insert(owned.command_buffer);pending_fences.insert(owned.fence);
 retired=false;assert(completion(0,true,retired)&&!retired);
 trace.clear();release(true,retired,true,commands_deferred_owner);
 assert(trace.empty()&&p.retired_graphics_commands.Count()==0);
 pending_commands.clear();pending_fences.clear();
 Gen5RetiredCommands::Resource queued{1,2,owned.command_buffer,owned.fence};
 DestroyGen5RetiredCommands(queued);assert(trace.size()==2);
 // Failed cached reset drops that pair and takes the original allocation path.
 assert(acquire(p,true,cb,fence));release(true,true);trace.clear();
 command_reset_result=-1;assert(acquire(p,true,cb,fence));command_reset_result=0;
 assert((trace==std::vector<std::string>{"reset-command","destroy-fence","free-command","allocate","create-fence"}));
 release(true,true);trace.clear();fence_reset_result=-1;
 assert(acquire(p,true,cb,fence));fence_reset_result=0;
 assert((trace==std::vector<std::string>{"reset-command","reset-fence","destroy-fence","free-command","allocate","create-fence"}));
 release(true,true);trace.clear();command_reset_result=VK_ERROR_DEVICE_LOST;
 assert(!acquire(p,true,cb,fence)&&p.permanently_failed&&last_failure==VK_ERROR_DEVICE_LOST);
 assert((trace==std::vector<std::string>{"reset-command","destroy-fence","free-command"}));
 release(true,false);assert(p.retired_graphics_commands.Count()==0);
 // Preserve old partial-create cleanup (CB allocated, fence creation failed).
 p.permanently_failed=false;command_reset_result=0;create_fence_result=-1;trace.clear();
 assert(!acquire(p,true,cb,fence)&&cb&&!fence);release(true,false);create_fence_result=0;
 assert((trace==std::vector<std::string>{"allocate","create-fence","free-command"}));
 allocate_result=-1;trace.clear();assert(!acquire(p,false,cb,fence));release(false,false);
 assert((trace==std::vector<std::string>{"allocate"}));
}
''')

    def test_scope_retirement_witness_and_existing_teardown_order(self):
        text = SOURCE.read_text()
        gfx = execution.block(text, 'bool ExecuteVulkanGen5Graphics(')
        self.assertIn('bool retired_commands_diagnostic{};', text)
        refresh = execution.block(text, 'void RefreshGen5ResidentDiagnostics(Presenter& presenter) {')
        self.assertIn('presenter.retired_commands_diagnostic=\n        Ps5TitleScopedDiagnosticEnabled("diag-ps5-retired-commands-scoped")', refresh)
        self.assertIn('const bool commands_may_defer = DeferredGen5DrawRetirementEnabled();', gfx)
        self.assertIn('draw.native_raster_domain && presenter.retired_commands_diagnostic &&\n        !commands_may_defer', gfx)
        self.assertIn('commands_may_defer, defer_colors,', gfx)
        self.assertIn('bool commands_submitted_and_retired{};', gfx)
        self.assertEqual(gfx.count('commands_submitted_and_retired = !deferred_submission;'), 1)
        failed_submit = gfx.index('return fail("gen5 graphics submit/retire", result);')
        self.assertGreater(gfx.index('commands_submitted_and_retired = !deferred_submission;'), failed_submit)
        self.assertIn('color_publication_complete, commands_deferred_owner, presenter.permanently_failed', gfx)
        teardown = execution.block(text, 'void DestroyPresenter(')
        self.assertLess(teardown.index('WaitForPresenterDeviceRetirement('),
                        teardown.index('retired_graphics_commands.Clear('))
        self.assertLess(teardown.index('retired_graphics_commands.Clear('),
                        teardown.index('vkDestroyCommandPool('))
        for name in ('bool PublishGen5PendingColorsLocked(',
                     'void ClearGen5DeferredDrawsAfterRetirement(Presenter& presenter) {'):
            self.assertNotIn('retired_graphics_commands', execution.block(text, name))
        self.assertNotIn('vkResetCommandPool', HEADER.read_text())
        self.assertNotIn('vkResetDescriptorPool', HEADER.read_text())


if __name__ == '__main__':
    unittest.main()
