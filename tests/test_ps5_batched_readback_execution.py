"""Execute producer-fused transfers; no phone/FPS claims."""
from pathlib import Path
import ast
import unittest
from tests import test_ps5_lazy_gpu_readback_execution as support

ROOT = Path(__file__).resolve().parents[1]


class BatchedReadback(unittest.TestCase):
    execute = support.LazyGpuReadback.execute

    def fixture(self):
        tree = ast.parse(Path(support.__file__).read_text())
        fragments = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant)
                     and isinstance(n.value, str) and n.value.startswith('\n#include <array>')]
        self.assertEqual(len(fragments), 1)
        api = fragments[0].split('int main(){', 1)[0]
        return ('#define LSX4_PS5_DESKTOP_PATH 1\n#include "' +
                (ROOT/'src/executor/ps5_desktop/gen5_lazy_gpu_readback.h').as_posix() + '"\n' + api)

    def test_same_producer_copy_has_no_second_submit_and_requires_real_retirement(self):
        self.execute(self.fixture() + r'''
int main(){std::mutex mutex;VkPhysicalDeviceMemoryProperties props{};props.memoryTypeCount=1;
 props.memoryTypes[0].propertyFlags=VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT|VK_MEMORY_PROPERTY_HOST_CACHED_BIT;
 auto pool=std::make_shared<Readback::Pool>(sizeof(Readback)+2048);
 auto make=[&](unsigned image,bool batch=true){return Readback::PrepareForRetiredProducer(Api{},mutex,
  H<VkDevice>(1),H<VkQueue>(2),3,props,std::make_shared<int>(image),H<VkImage>(image),16,16,1024,
  64*1024*1024,pool,VK_IMAGE_ASPECT_COLOR_BIT,batch);};
 for(unsigned i=0;i<200;++i){
  auto source=make(i+8);assert(source&&live==2&&!copies&&!submits&&!waits);
  std::array<uint8_t,1024>out;out.fill(0x77);
  assert(!source->ReadRetired(out)&&!source->ActivateAfterRetirement(true));
  assert(!source->RecordInProducer({}));
  assert(source->RecordInProducer(H<VkCommandBuffer>(99))&&recorded_image==i+8);
  assert(!source->RecordInProducer(H<VkCommandBuffer>(99)));
  assert(!source->ReadRetired(out)&&!source->ActivateAfterRetirement(false));
  for(auto v:out)assert(v==0x77);
  // External producer's real successful fence is the authority for this call.
  backing.fill(uint8_t(i));assert(source->ActivateAfterRetirement(true));
  assert(!source->RecordInProducer(H<VkCommandBuffer>(99)));
  assert(source->ReadRetired(out));for(auto v:out)assert(v==uint8_t(i));
  assert(!submits&&!waits&&!resets&&step==4);copies=0;
 }
 assert(allocations==1&&pool->Stats().hits==199&&pool->Stats().owned==sizeof(Readback)+2048);
 // The lazy path must never take a buffer-only owner as a command/fence owner.
 auto lazy=make(99,false);assert(lazy&&live==4&&allocations==2);
 lazy.reset();pool->Close();assert(!live&&!pool->Stats().owned);
}
''')

    def test_batch_setup_failure_budget_and_inactive_close_never_publish(self):
        self.execute(self.fixture() + r'''
int main(){std::mutex mutex;VkPhysicalDeviceMemoryProperties props{};props.memoryTypeCount=1;
 props.memoryTypes[0].propertyFlags=VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT|VK_MEMORY_PROPERTY_HOST_CACHED_BIT;
 auto make=[&](size_t budget=64*1024*1024){return Readback::PrepareForRetiredProducer(Api{},mutex,
  H<VkDevice>(1),H<VkQueue>(2),3,props,std::make_shared<int>(8),H<VkImage>(8),16,16,1024,
  budget,{},VK_IMAGE_ASPECT_COLOR_BIT,true);};
 for(unsigned failure=1;failure<=4;++failure){step=0;fail_step=failure;assert(!make()&&!live);}
 fail_step=0;assert(!make(sizeof(Readback)+2047)&&!live);
 auto source=make();assert(source&&live==2&&!copies&&!submits);
 assert(!source->FreezeForDeviceClose()&&!live);
 assert(!source->ActivateAfterRetirement(true)&&!source->RecordInProducer(H<VkCommandBuffer>(99)));
 dead=true;source.reset();assert(!submits&&!waits);
}
''')

    def test_real_both_plane_barrier_and_single_plane_copy_survive_pool_reuse_in_both_modes(self):
        self.execute(self.fixture()+r'''
int main(){std::mutex mutex;VkPhysicalDeviceMemoryProperties props{};props.memoryTypeCount=1;
 props.memoryTypes[0].propertyFlags=VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT|VK_MEMORY_PROPERTY_HOST_CACHED_BIT;
 auto pool=std::make_shared<Readback::Pool>(16384);
 for(bool batch:{false,true})for(unsigned i=0;i<8;++i){
  const auto plane=i%2?VK_IMAGE_ASPECT_STENCIL_BIT:VK_IMAGE_ASPECT_DEPTH_BIT;
  const auto mask=i<4?VK_IMAGE_ASPECT_DEPTH_BIT|VK_IMAGE_ASPECT_STENCIL_BIT:plane;
  auto source=Readback::PrepareForRetiredProducer(Api{},mutex,H<VkDevice>(1),H<VkQueue>(2),3,
   props,std::make_shared<int>(8),H<VkImage>(8),16,16,1024,64*1024*1024,pool,plane,batch,mask);
  assert(source);if(batch)assert(source->RecordInProducer(H<VkCommandBuffer>(99)));
  assert(recorded_barrier_aspect==mask&&recorded_copy_aspect==plane);
  std::array<uint8_t,1024>out{};assert(!source->ReadRetired(out));
  assert(source->ActivateAfterRetirement(true)&&source->ReadRetired(out));
 }
 assert(pool->Stats().hits>=12);pool->Close();assert(!live);
}
''')

    def test_malformed_aspect_pairs_refuse_before_allocation_and_renderer_supplies_actual_source_mask(self):
        self.execute(self.fixture()+r'''
int main(){std::mutex mutex;VkPhysicalDeviceMemoryProperties props{};
 for(auto plane:{VK_IMAGE_ASPECT_COLOR_BIT,VK_IMAGE_ASPECT_DEPTH_BIT,VK_IMAGE_ASPECT_STENCIL_BIT})
 for(auto mask:std::array<VkImageAspectFlags,5>{VK_IMAGE_ASPECT_COLOR_BIT,VK_IMAGE_ASPECT_DEPTH_BIT,VK_IMAGE_ASPECT_STENCIL_BIT,
               VK_IMAGE_ASPECT_DEPTH_BIT|VK_IMAGE_ASPECT_STENCIL_BIT,0x100000}){
  if(mask==plane||((mask==(VK_IMAGE_ASPECT_DEPTH_BIT|VK_IMAGE_ASPECT_STENCIL_BIT))&&plane!=VK_IMAGE_ASPECT_COLOR_BIT))continue;
  assert(!Readback::PrepareForRetiredProducer(Api{},mutex,H<VkDevice>(1),H<VkQueue>(2),3,
   props,std::make_shared<int>(8),H<VkImage>(8),16,16,1024,64*1024*1024,{},plane,true,mask));
  assert(!live&&!step&&!copies);
 }
}
''')
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        self.assertIn('presenter.resident_attachment_flow && !demand_readback, source_aspects, demand_readback)',text)
        self.assertIn('plane == 0 ? VK_IMAGE_ASPECT_DEPTH_BIT : VK_IMAGE_ASPECT_STENCIL_BIT,\n                        pending.depth_aspect)',text)

    def test_demand_unobserved_keeps_pin_and_budget_without_copy_commands(self):
        self.execute(self.fixture()+r'''
int main(){std::mutex mutex;VkPhysicalDeviceMemoryProperties props{};props.memoryTypeCount=1;
 props.memoryTypes[0].propertyFlags=VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT|VK_MEMORY_PROPERTY_HOST_CACHED_BIT;
 auto pool=std::make_shared<Readback::Pool>(sizeof(Readback)+2048);
 for(unsigned i=0;i<100;++i){auto pin=std::make_shared<int>(i);std::weak_ptr<const int>weak=pin;
  auto source=Readback::PrepareForRetiredProducer(Api{},mutex,H<VkDevice>(1),H<VkQueue>(2),3,
   props,pin,H<VkImage>(i+8),16,16,1024,sizeof(Readback)+2048,pool,VK_IMAGE_ASPECT_COLOR_BIT,false,0,true);
  pin.reset();assert(source&&!weak.expired()&&live==2&&step==4&&!copies&&!submits&&!waits);
  std::array<uint8_t,1024>out;out.fill(0x77);assert(!source->ReadRetired(out));
  assert(!source->ActivateAfterRetirement(false)&&source->ActivateAfterRetirement(true));
  assert(!source->RecordInProducer(H<VkCommandBuffer>(99)));
  source.reset();assert(weak.expired()&&live==2&&!copies&&!submits);
 }
 assert(pool->Stats().hits==99&&pool->Stats().owned==sizeof(Readback)+2048);
 pool->Close();assert(!live);
}
''')

    def test_demand_observer_freeze_and_recycle_record_current_image_and_aspects(self):
        self.execute(self.fixture()+r'''
int main(){std::mutex mutex;VkPhysicalDeviceMemoryProperties props{};props.memoryTypeCount=1;
 props.memoryTypes[0].propertyFlags=VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT|VK_MEMORY_PROPERTY_HOST_CACHED_BIT;
 auto pool=std::make_shared<Readback::Pool>(sizeof(Readback)+2048);
 for(unsigned i=0;i<8;++i){const auto before=copies;
  const auto plane=i%2?VK_IMAGE_ASPECT_STENCIL_BIT:VK_IMAGE_ASPECT_DEPTH_BIT;
  auto source=Readback::PrepareForRetiredProducer(Api{},mutex,H<VkDevice>(1),H<VkQueue>(2),3,
   props,std::make_shared<int>(i),H<VkImage>(i+8),16,16,1024,64*1024*1024,pool,plane,false,
   VK_IMAGE_ASPECT_DEPTH_BIT|VK_IMAGE_ASPECT_STENCIL_BIT,true);
  assert(source&&copies==before&&source->ActivateAfterRetirement(true));
  std::array<uint8_t,1024>out{};assert(source->ReadRetired(out));
  assert(recorded_image==i+8&&recorded_copy_aspect==plane&&
   recorded_barrier_aspect==(VK_IMAGE_ASPECT_DEPTH_BIT|VK_IMAGE_ASPECT_STENCIL_BIT));
  assert(copies==before+1&&submits==i+1&&waits==i+1&&!inflight);
  for(auto v:out)assert(v==0x39);
  assert(source->ReadRetired(out)&&copies==before+1);
 }
 assert(allocations==1&&pool->Stats().hits==7);pool->Close();assert(!live);
 auto source=Readback::PrepareForRetiredProducer(Api{},mutex,H<VkDevice>(1),H<VkQueue>(2),3,
  props,std::make_shared<int>(8),H<VkImage>(8),16,16,1024,64*1024*1024,{},VK_IMAGE_ASPECT_COLOR_BIT,false,0,true);
 assert(source&&source->ActivateAfterRetirement(true)&&source->FreezeForDeviceClose()&&!live);
 dead=true;std::array<uint8_t,1024>out{};assert(source->ReadRetired(out));for(auto v:out)assert(v==0x39);
}
''')

    def test_demand_late_setup_failure_never_publishes_and_releases_original_pin(self):
        self.execute(self.fixture()+r'''
int main(){std::mutex mutex;VkPhysicalDeviceMemoryProperties props{};props.memoryTypeCount=1;
 props.memoryTypes[0].propertyFlags=VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT|VK_MEMORY_PROPERTY_HOST_CACHED_BIT;
 for(unsigned failure=5;failure<=9;++failure){step=0;fail_step=failure;
  auto pin=std::make_shared<int>(8);std::weak_ptr<const int>weak=pin;
  auto source=Readback::PrepareForRetiredProducer(Api{},mutex,H<VkDevice>(1),H<VkQueue>(2),3,
   props,pin,H<VkImage>(8),16,16,1024,64*1024*1024,{},VK_IMAGE_ASPECT_COLOR_BIT,false,0,true);
  pin.reset();assert(source&&!weak.expired()&&source->ActivateAfterRetirement(true));
  std::array<uint8_t,1024>out;out.fill(0x77);assert(!source->ReadRetired(out)&&!submits&&!waits);
  for(auto v:out)assert(v==0x77);source.reset();assert(weak.expired()&&!live);
 }
}
''')


if __name__ == '__main__':
    unittest.main()
