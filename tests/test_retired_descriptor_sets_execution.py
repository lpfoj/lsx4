"""Execute production fence-owned descriptor reuse and allocator pressure handling."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / 'funnel-arm/src/video_core/renderer_vulkan'


class RetiredDescriptors(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_lifetime_identity_and_retirement(self):
        header = (R/'vk_retired_descriptor_cache.h').read_text().replace('#pragma once', '')
        self.execute(header + r'''
#include <cassert>
int main() {
 Vulkan::RetiredDescriptorCache<int> c;
 c.Add(11, 101, 0); c.Add(11, 102, 0);
 auto a=c.Acquire(11,0,1,false), b=c.Acquire(11,0,1,false);
 assert(a&&b&&a->set!=b->set);
 assert(!c.Acquire(11,0,2,false)); // neither has retired
 assert(!c.Acquire(11,99,1,false)); // never twice within a recording
 assert(!c.Acquire(11,1,2,true)); // device loss is not completion
 assert(!c.Acquire(12,1,2,false)); // recycled raw layout is not identity
 auto d=c.Acquire(11,1,2,false); assert(d&&d->set==a->set);
 c.Add(11,201,1); c.ForgetPool(0);
 auto e=c.Acquire(11,2,3,false); assert(e&&e->set==201);
 assert(!c.Acquire(11,99,3,false));
 c.ForgetPool(1); assert(!c.Acquire(11,99,4,false));
}
''')

    def test_actual_allocator_bounds_and_both_profile_batches(self):
        source = (R/'vk_resource_pool.cpp').read_text()
        start = source.index('vk::DescriptorSet DescriptorHeap::TryCommitRetired(')
        body = source[start:source.index('\n#endif', start)]
        header = (R/'vk_retired_descriptor_cache.h').read_text().replace('#pragma once', '')
        self.execute(header + r'''
#include <array>
#include <vector>
#include <set>
#include <cassert>
#include <string>
using u64=uint64_t; using u32=uint32_t;
#define ASSERT(x) assert(x)
#define ASSERT_MSG(x,...) assert(x)
namespace vk {
using DescriptorSet=u64; using DescriptorSetLayout=u64; using DescriptorPool=u64;
enum class Result {eSuccess,eErrorOutOfPoolMemory,eErrorFragmentedPool};
enum class DescriptorPoolCreateFlagBits {eUpdateAfterBind};
struct DescriptorPoolSize {int value;};
struct DescriptorSetAllocateInfo {u64 descriptorPool; u32 descriptorSetCount; const u64* pSetLayouts;};
struct DescriptorPoolCreateInfo {DescriptorPoolCreateFlagBits flags; u32 maxSets,poolSizeCount; const DescriptorPoolSize* pPoolSizes;};
std::string to_string(Result) {return {};}
}
struct Master {
 u64 current=1,completed=0; bool lost=false;
 u64 CurrentTick(){return current;} u64 KnownGpuTick(){return completed;}
 bool IsDeviceLost(){return lost;} bool IsFree(u64 t){return !lost&&t<=completed;}
};
struct Device {
 std::vector<u32> used{0}; std::vector<u32> resets{0}; u64 next=1,calls=0;
 std::pair<vk::Result,u64> createDescriptorPool(vk::DescriptorPoolCreateInfo) {
  used.push_back(0); resets.push_back(0);return {vk::Result::eSuccess,used.size()-1};
 }
 vk::Result allocateDescriptorSets(const vk::DescriptorSetAllocateInfo* p,u64* out) {
  ++calls;auto& n=used[p->descriptorPool];
  if(n+p->descriptorSetCount>64)return vk::Result::eErrorOutOfPoolMemory;
  n+=p->descriptorSetCount;
  for(u32 i=0;i<p->descriptorSetCount;++i)out[i]=next++;
  return vk::Result::eSuccess;
 }
 vk::Result resetDescriptorPool(u64 p){used[p]=0;++resets[p];return vk::Result::eSuccess;}
};
namespace Vulkan {
struct DescriptorHeap {
 static constexpr u32 DescriptorSetBatchCapacity=32;
 struct RetainedPool {u64 handle,last_tick=0;bool full=false;};
 Master* master_semaphore;Device device;
 u32 descriptor_set_batch=32,descriptor_heap_count=1024;
 std::array<vk::DescriptorPoolSize,1> pool_sizes{};
 std::vector<RetainedPool> retained_pools;
 RetiredDescriptorCache<u64> retired_sets;
 u64 retained_hits=0,retained_allocations=0,retained_resets=0,retained_fallbacks=0;
 vk::DescriptorSet TryCommitRetired(vk::DescriptorSetLayout,u64);
};
''' + body + r'''
}
int main() {
 for(u32 batch:{4,32}) { // legacy/mobile and current allocation profiles
  Master m;Vulkan::DescriptorHeap h;h.master_semaphore=&m;h.descriptor_set_batch=batch;
  std::set<u64> issued;
  for(unsigned i=0;i<1024;++i){auto s=h.TryCommitRetired(3,77);assert(s&&issued.insert(s).second);}
  assert(!h.TryCommitRetired(3,77)); // bounded arena, ordinary allocator fallback
  assert(h.retained_pools.size()==16&&h.retained_resets==0);
  m.current=2; assert(!h.TryCommitRetired(3,77)); // prior tick still in flight
  m.completed=1;auto calls=h.device.calls;
  for(unsigned i=0;i<1024;++i){auto s=h.TryCommitRetired(3,77);assert(issued.count(s));}
  assert(h.device.calls==calls&&h.retained_hits>=1024); // zero driver allocations
  assert(!h.TryCommitRetired(3,77));
  m.current=3; m.completed=2; m.lost=true;
  assert(!h.TryCommitRetired(3,77));m.lost=false;
  auto fresh=h.TryCommitRetired(3,88); // same VkLayout, DIFFERENT pipeline lifetime
  assert(fresh&&!issued.count(fresh)&&h.retained_resets==1);
  assert(h.retained_pools[0].last_tick==3); // reset pool is now protected
  auto old=h.TryCommitRetired(3,77);assert(old&&issued.count(old));
  assert(old>64); // reset pool's old handles were purged before vkReset
 }
}
''')

    def test_default_off_ps4_only_and_fresh_descriptor_writes(self):
        source = (R/'vk_resource_pool.cpp').read_text()
        self.assertIn('"run-enable-retired-descriptor-sets"', source)
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled(', source)
        self.assertIn('#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)', source)
        self.assertIn('master_semaphore->Wait(pool.last_tick);', source)
        pipeline = (R/'vk_pipeline_common.cpp').read_text()
        self.assertIn('desc_heap.CommitGraphics(*desc_layout, identity)', pipeline)

        begin = pipeline.index('desc_heap.CommitGraphics(')
        tail = pipeline[begin:]
        self.assertIn('set_write.dstSet = desc_set;', tail)
        self.assertIn('updateDescriptorSets(set_writes, {})', tail)
        self.assertIn('bindDescriptorSets(bind_point, *pipeline_layout, 0, desc_set, {})', tail)


if __name__ == '__main__':
    unittest.main()
