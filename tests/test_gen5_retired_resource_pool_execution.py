"""Retired-only allocation reuse: exact keys, ownership transfer and budget."""
from pathlib import Path
import unittest
import test_exact_snapshot_retry_execution as execution
ROOT=Path(__file__).resolve().parents[1]
class RetiredPool(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute
    def test_ownership_keys_retirement_and_eviction(self):
        header=(ROOT/'src/executor/ps5_desktop/gen5_retired_resource_pool.h').as_posix()
        self.execute('#include "'+header+'"\n#include <array>\n#include <cassert>\n'
            '#include <vector>\nusing namespace Lsx4::Ps5Desktop;\n'+r'''
int main(){
 using Key=std::array<uint64_t,3>;struct R{int id{};};
 Gen5RetiredResourcePool<Key,R> pool(100,2);std::vector<int> freed;
 auto destroy=[&](R& r){assert(r.id);freed.push_back(r.id);r={};};
 Key key{16,3,1};R one{1},out{};
 assert(!pool.Return(key,one,50,false,destroy));assert(one.id==1&&pool.Count()==0);
 assert(pool.Return(key,one,50,true,destroy));assert(!one.id&&pool.RetainedBytes()==50);
 for(unsigned field=0;field<3;++field){auto other=key;++other[field];assert(!pool.Take(other,out));}
 assert(pool.Take(key,out)&&out.id==1&&pool.RetainedBytes()==0);
 R empty{};assert(!pool.Take(key,empty)&&!empty.id); // Exclusive checkout; no duplicated handle.
 assert(pool.Return(key,out,50,true,destroy)&&!out.id);
 R two{2};Key key2{32,3,1};assert(pool.Return(key2,two,50,true,destroy));
 R three{3};Key key3{64,3,1};assert(pool.Return(key3,three,70,true,destroy));
 assert(freed==std::vector<int>({1,2})&&pool.RetainedBytes()==70&&pool.Count()==1);
 R large{4};assert(!pool.Return(key,large,101,true,destroy)&&large.id==4);
 assert(!pool.Return(key,large,0,true,destroy));destroy(large);
 pool.Clear(destroy);assert(!pool.Count()&&!pool.RetainedBytes());
 assert(freed==std::vector<int>({1,2,4,3}));
 Gen5RetiredResourcePool<Key,R> zero(100,0);R last{5};
 assert(!zero.Return(key,last,1,true,destroy)&&last.id==5);destroy(last);
 Gen5RetiredResourcePool<Key,R> sized(500,8);R small{6},big{7};
 assert(sized.Return(Key{40,3,1},small,40,true,destroy));
 assert(sized.Return(Key{100,3,1},big,100,true,destroy));
 auto fits=[](const Key& k){return k[0]>=30&&k[1]==3&&k[2]==1;};
 assert(sized.TakeCompatible(fits,out)&&out.id==6);destroy(out);
 assert(sized.TakeCompatible(fits,out)&&out.id==7);destroy(out);
 assert(!sized.TakeCompatible(fits,out));
}
''')
    def test_production_retirement_and_initialization(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        draw=execution.block(text,'bool ExecuteVulkanGen5Graphics(')
        create=draw[draw.index('    const auto create_buffer ='):draw.index('    const auto create_guest_buffers =')]
        self.assertIn('InitializeGen5MappedUpload(',create)
        self.assertIn('return initialize(); // Full initialization/admission on EVERY checkout.',create)
        self.assertIn('static_cast<std::size_t>(buffer.allocation_bytes),pool_resources_retired,destroy_buffer_raw',draw)
        self.assertIn('draw.native_raster_domain && presenter.retired_buffer_pool_diagnostic',draw)
        pending=draw.index('pool_resources_retired=false;')
        submit=draw.index('SubmitCommandBuffersAndRetire(',pending)
        failed=draw.index('if (result != VK_SUCCESS)',submit)
        retired=draw.index('pool_resources_retired=!deferred_submission;',failed)
        self.assertLess(pending,submit);self.assertLess(failed,retired)
        self.assertIn('return fail("gen5 graphics submit/retire", result);',draw[failed:retired])


        self.assertIn('result = SubmitGen5DeferredDraw(presenter, std::move(owned));',draw)
        release=execution.block(text,'void ClearGen5DeferredDrawsAfterRetirement(Presenter& presenter) {')
        self.assertIn('presenter.retired_buffers.Return(',release)
        drain=execution.block(text,'VkResult DrainGen5DeferredDraws(Presenter& presenter) {')
        self.assertLess(drain.index('WaitForSubmittedFenceAndRetire('),
                        drain.rindex('ClearGen5DeferredDrawsAfterRetirement('))
        self.assertLess(drain.index('vkQueueSubmit('),drain.index('draw.submitted = true'))
        self.assertLess(drain.index('draw.submitted = true'),drain.index('WaitForSubmittedFenceAndRetire('))
        enqueue=execution.block(text,'VkResult SubmitGen5DeferredDraw(')
        self.assertNotIn('vkQueueSubmit(',enqueue)
        destroy=execution.block(text,'void DestroyPresenter(')
        self.assertLess(destroy.index('WaitForPresenterDeviceRetirement('),destroy.index('retired_buffers.Clear('))
        self.assertLess(destroy.index('retired_buffers.Clear('),destroy.index('vkDestroyDevice('))
        compute=execution.block(text,'bool ExecuteVulkanGen5ComputeImages(')
        self.assertNotIn('retired_buffers',compute)
if __name__=='__main__':unittest.main()
