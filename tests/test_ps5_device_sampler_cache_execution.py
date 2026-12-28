"""Exact sampler parameters and original native retirement, not an FPS claim."""
from pathlib import Path
import unittest
from tests import test_ps5_queued_vulkan_fence_execution as native
from tests import test_exact_snapshot_retry_execution as extract

ROOT=Path(__file__).resolve().parents[1]
HEADER=ROOT/'src/executor/ps5_desktop/gen5_device_sampler_cache.h'

class DeviceSamplers(unittest.TestCase):
    execute=native.QueuedVulkanFence.execute

    def fixture(self):
        return native.QueuedVulkanFence().fixture()+'\n#include "'+HEADER.as_posix()+'"\n'+r'''
unsigned sampler_creates{},sampler_destroys{};
VkResult sampler_result=VK_SUCCESS;
std::shared_ptr<State> sampler_state;
VkResult VKAPI_CALL CreateSampler(VkDevice,const VkSamplerCreateInfo*,const VkAllocationCallbacks*,VkSampler*out){
 assert(!sampler_state||!sampler_state->dead);++sampler_creates;
 if(sampler_result==VK_SUCCESS)*out=H<VkSampler>(1000+sampler_creates);
 return sampler_result;
}
void VKAPI_CALL DestroySampler(VkDevice,VkSampler sampler,const VkAllocationCallbacks*){
 assert(sampler&&(!sampler_state||(!sampler_state->dead&&!sampler_state->accepted&&!sampler_state->prefix)));
 ++sampler_destroys;
}
VkSamplerCreateInfo Info(){VkSamplerCreateInfo i{};i.sType=VK_STRUCTURE_TYPE_SAMPLER_CREATE_INFO;
 i.maxAnisotropy=1.0f;i.maxLod=16.0f;return i;}
template<size_t N>VkSampler borrow(Gen5DeviceSamplerCache<N>&cache,const VkSamplerCreateInfo&i){
 VkSampler out{};auto result=cache.Borrow(H<VkDevice>(1),7,i,CreateSampler,DestroySampler,out);
 assert(result&&*result==VK_SUCCESS&&out);return out;
}
'''

    def test_every_core_creation_field_is_in_exact_key(self):
        self.execute(self.fixture()+r'''
int main(){Gen5DeviceSamplerCache<64>cache;auto original=Info();auto base=borrow(cache,original);
 assert(borrow(cache,original)==base&&sampler_creates==1);
 auto check=[&](VkSamplerCreateInfo i){auto n=sampler_creates;auto h=borrow(cache,i);
  assert(h!=base&&sampler_creates==n+1);assert(borrow(cache,i)==h&&sampler_creates==n+1);};
 auto i=original;i.flags=1;check(i);
 i=original;i.magFilter=VK_FILTER_LINEAR;check(i);
 i=original;i.minFilter=VK_FILTER_LINEAR;check(i);
 i=original;i.mipmapMode=VK_SAMPLER_MIPMAP_MODE_LINEAR;check(i);
 i=original;i.addressModeU=VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE;check(i);
 i=original;i.addressModeV=VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE;check(i);
 i=original;i.addressModeW=VK_SAMPLER_ADDRESS_MODE_CLAMP_TO_EDGE;check(i);
 i=original;i.mipLodBias=-0.0f;check(i); // Do not erase exact float distinctions.
 i=original;i.anisotropyEnable=VK_TRUE;check(i);
 i=original;i.maxAnisotropy=2.0f;check(i);
 i=original;i.compareEnable=VK_TRUE;check(i);
 i=original;i.compareOp=VK_COMPARE_OP_ALWAYS;check(i);
 i=original;i.minLod=1.0f;check(i);
 i=original;i.maxLod=8.0f;check(i);
 i=original;i.borderColor=VK_BORDER_COLOR_FLOAT_OPAQUE_WHITE;check(i);
 i=original;i.unnormalizedCoordinates=VK_TRUE;check(i);
 assert(sampler_creates==17&&!sampler_destroys);cache.CloseAfterDeviceRetirement();
 assert(sampler_destroys==17);cache.CloseAfterDeviceRetirement();assert(sampler_destroys==17);
}
''')

    def test_capacity_domain_extensions_failure_and_closed_cache_preserve_fallback(self):
        self.execute(self.fixture()+r'''
int main(){Gen5DeviceSamplerCache<1>cache;auto info=Info();auto first=borrow(cache,info);VkSampler out{};
 auto bypass=[&](VkDevice device,uint64_t gen,VkSamplerCreateInfo i){
  auto n=sampler_creates;assert(!cache.Borrow(device,gen,i,CreateSampler,DestroySampler,out));
  assert(!out&&sampler_creates==n&&!sampler_destroys);};
 bypass(H<VkDevice>(2),7,info);bypass(H<VkDevice>(1),8,info);
 auto changed=info;changed.maxLod=8;bypass(H<VkDevice>(1),7,changed);
 changed=info;changed.pNext=H<const void*>(7);bypass(H<VkDevice>(1),7,changed);
 changed=info;changed.sType=VK_STRUCTURE_TYPE_APPLICATION_INFO;bypass(H<VkDevice>(1),7,changed);
 assert(borrow(cache,info)==first&&sampler_creates==1);
 Gen5DeviceSamplerCache<>failure;sampler_result=VK_ERROR_DEVICE_LOST;
 auto result=failure.Borrow(H<VkDevice>(1),7,info,CreateSampler,DestroySampler,out);
 assert(result&&*result==VK_ERROR_DEVICE_LOST&&!out&&sampler_creates==2&&!sampler_destroys);
 sampler_result=VK_SUCCESS;assert(borrow(failure,info)&&sampler_creates==3);
 failure.CloseAfterDeviceRetirement();cache.CloseAfterDeviceRetirement();assert(sampler_destroys==2);
 auto n=sampler_creates;assert(!cache.Borrow(H<VkDevice>(1),7,info,CreateSampler,DestroySampler,out));
 assert(!out&&sampler_creates==n);
}
''')

    def test_sampler_survives_pending_original_native_submission(self):
        self.execute(self.fixture()+r'''
int main(){sampler_state=std::make_shared<State>();auto s=sampler_state;std::mutex queue;
 Gen5DeviceSamplerCache<1>cache;auto info=Info();auto sampler=borrow(cache,info);
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);assert(p);
 auto producer=p.resolution.Producer();assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);
 assert(borrow(cache,info)==sampler&&!sampler_destroys&&!s->waits);
 // Cache pressure cannot evict a handle still referenced by recorded GPU work.
 info.minLod=1;VkSampler out{};
 assert(!cache.Borrow(H<VkDevice>(1),7,info,CreateSampler,DestroySampler,out));
 assert(!out&&!sampler_destroys&&!s->waits&&s->accepted);
 assert(producer->AwaitRetirement());assert(s->waits==1&&!s->accepted&&!sampler_destroys);
 cache.CloseAfterDeviceRetirement();assert(sampler_destroys==1);
 p.native.reset();s->dead=true;
}
''')

    def test_graphics_borrowed_handles_are_not_moved_to_exclusive_deferred_cleanup(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        graphics=source[source.index('bool ExecuteVulkanGen5Graphics('):]
        self.assertIn('presenter.reference_combat_flow && draw.native_raster_domain',graphics)
        self.assertIn('reuse_draw_samplers ? owned_samplers : samplers',graphics)
        self.assertIn('owned.samplers = reuse_draw_samplers ? std::move(owned_samplers) : std::move(samplers)',graphics)
        self.assertIn('if (reuse_draw_samplers) owned_samplers.push_back(sampler)',graphics)
        cleanup=extract.block(source,'void DestroyPresenter(')
        close=cleanup.index('device_samplers.CloseAfterDeviceRetirement()')
        for step in ('WaitForPresenterDeviceRetirement(presenter)',
                     'ClearGen5DeferredDrawsAfterRetirement(presenter)',
                     'graphics_pipeline_bundles.Clear()', 'DestroyGen5ComputePipelineCache(presenter)'):
            self.assertLess(cleanup.index(step),close)
        self.assertLess(close,cleanup.index('vkDestroyDevice('))

if __name__=='__main__':unittest.main()
