"""Execute the production descriptor schema/packing, including stale-resource changes."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as execution
from test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
RENDERER = ROOT / 'funnel-arm/src/video_core/renderer_vulkan'


class DescriptorTemplateExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_real_vulkan_hpp_overload_passes_payload_not_address_of_pointer(self):


        common = (RENDERER / 'vk_pipeline_common.cpp').read_text()
        start = common.index('            instance.GetDevice().updateDescriptorSetWithTemplate(')
        statement = common[start:common.index(';', start) + 1]
        source = r'''
#include <cassert>
#include <array>
#include <cstdlib>
#define VULKAN_HPP_DISPATCH_LOADER_DYNAMIC 1
#define VK_NO_PROTOTYPES
#include <vulkan/vulkan.hpp>
VULKAN_HPP_DEFAULT_DISPATCH_LOADER_DYNAMIC_STORAGE
const void* expected;
static VKAPI_ATTR void VKAPI_CALL Update(VkDevice, VkDescriptorSet,
    VkDescriptorUpdateTemplate, const void* data) { if(data!=expected) std::exit(41); }
struct Instance { vk::Device GetDevice() const {return vk::Device{(VkDevice)1};} } instance;
int main() {
 VULKAN_HPP_DEFAULT_DISPATCHER.vkUpdateDescriptorSetWithTemplate=&Update;
 std::array<vk::DescriptorBufferInfo,3> payload{};
 vk::DescriptorSet desc_set{(VkDescriptorSet)2};
 vk::DescriptorUpdateTemplate handle{(VkDescriptorUpdateTemplate)3};
 auto* descriptor_update_template=&handle;
 expected=payload.data();
''' + statement + '\n}\n'
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-descriptor-hpp-') as directory:
            cpp, exe = Path(directory)/'test.cpp', Path(directory)/'test.exe'
            cpp.write_text(source)
            include = str(ROOT/'externals/vulkan-headers/include')
            args = [f'/I{include}', str(cpp), f'/Fe:{exe}'] if msvc else ['-I', include, str(cpp), '-o', str(exe)]
            result = subprocess.run(compiler + args, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(exe)], cwd=directory, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            cpp.write_text(source.replace('static_cast<const void*>(payload.data())', 'payload.data()'))
            result = subprocess.run(compiler + args, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(exe)], cwd=directory, capture_output=True, text=True)
            self.assertEqual(result.returncode, 41)

    def test_payload_is_fresh_and_unsupported_shapes_fall_back(self):
        header = (RENDERER / 'vk_descriptor_update_plan.h').read_text()
        header = header.replace('#pragma once', '').replace(
            '#include "video_core/renderer_vulkan/vk_common.h"', '')
        self.execute(r'''
#include <cstdint>
#include <cstddef>
#include <cassert>
#include <cstring>
#include <array>
namespace vk {
enum class DescriptorType {eUniformBuffer,eStorageBuffer,eUniformBufferDynamic,
eStorageBufferDynamic,eSampler,eCombinedImageSampler,eSampledImage,eStorageImage,
eInputAttachment,eUniformTexelBuffer,eStorageTexelBuffer,eInlineUniformBlock};
using BufferView=uint64_t;
struct DescriptorBufferInfo {uint64_t buffer,offset,range;};
struct DescriptorImageInfo {uint64_t sampler,imageView; uint32_t imageLayout;};
struct WriteDescriptorSet {
 const void* pNext=nullptr; uint32_t dstBinding=0,dstArrayElement=0,descriptorCount=0;
 DescriptorType descriptorType=DescriptorType::eUniformBuffer;
 const DescriptorBufferInfo* pBufferInfo=nullptr;
 const DescriptorImageInfo* pImageInfo=nullptr;
 const BufferView* pTexelBufferView=nullptr;
};
struct DescriptorUpdateTemplateEntry {
 uint32_t dstBinding,dstArrayElement,descriptorCount; DescriptorType descriptorType;
 size_t offset,stride;
};
}
''' + header + r'''
int main() {
 using namespace vk; using Vulkan::DescriptorUpdatePlan;
 DescriptorUpdatePlan plan; DescriptorUpdatePlan::Payload packet;
 std::array buffers{DescriptorBufferInfo{11,84,1024},DescriptorBufferInfo{12,52,2048}};
 DescriptorImageInfo image{13,14,7};
 std::array<BufferView,2> views{15,16};
 std::array<WriteDescriptorSet,3> writes{{
  {.dstBinding=5,.dstArrayElement=2,.descriptorCount=2,.descriptorType=DescriptorType::eStorageBuffer,.pBufferInfo=buffers.data()},
  {.dstBinding=7,.descriptorCount=1,.descriptorType=DescriptorType::eCombinedImageSampler,.pImageInfo=&image},
  {.dstBinding=9,.descriptorCount=2,.descriptorType=DescriptorType::eUniformTexelBuffer,.pTexelBufferView=views.data()}
 }};
 assert(plan.Initialize(writes)); assert(plan.Pack(writes,packet));
 assert(plan.entries[0].dstArrayElement==2 && plan.entries[1].offset==2*sizeof(packet[0]));
 assert(plan.entries[2].stride==sizeof(packet[0]));
 assert(!memcmp(packet[1].bytes.data(),&buffers[1],sizeof(buffers[1])));
 assert(!memcmp(packet[2].bytes.data(),&image,sizeof(image)));
 assert(!memcmp(packet[4].bytes.data(),&views[1],sizeof(views[1])));
 // Real relocation/rebinding: no previous mesh handle/offset/view can survive.
 for(uint64_t generation=1;generation<10000;++generation) {
  buffers[0]={generation*17,generation*84,generation+1024};
  buffers[1]={generation*19,generation*52,generation+2048};
  image={generation*23,generation*29,uint32_t(generation%8)};
  views={generation*31,generation*37};
  assert(plan.Pack(writes,packet));
  assert(!memcmp(packet[0].bytes.data(),buffers.data(),sizeof(buffers[0])));
  assert(!memcmp(packet[1].bytes.data(),&buffers[1],sizeof(buffers[1])));
  assert(!memcmp(packet[2].bytes.data(),&image,sizeof(image)));
  assert(!memcmp(packet[4].bytes.data(),&views[1],sizeof(views[1])));
 }
 // Null handles are legitimate when the existing route admitted nullDescriptor.
 buffers[0]={0,0,0}; assert(plan.Pack(writes,packet));
 assert(!memcmp(packet[0].bytes.data(),&buffers[0],sizeof(buffers[0])));
 auto bad=writes;
 bad[0].dstBinding++; assert(!plan.Pack(bad,packet));
 bad=writes; bad[0].dstArrayElement++; assert(!plan.Pack(bad,packet));
 bad=writes; bad[0].descriptorCount--; assert(!plan.Pack(bad,packet));
 bad=writes; bad[0].descriptorType=DescriptorType::eUniformBuffer; assert(!plan.Pack(bad,packet));
 bad=writes; bad[0].pNext=&image; assert(!plan.Pack(bad,packet)); assert(!plan.Initialize(bad));
 bad=writes; bad[1].pImageInfo=nullptr; assert(!plan.Initialize(bad));
 bad=writes; bad[0].descriptorCount=0; assert(!plan.Initialize(bad));
 bad=writes; bad[0].descriptorCount=UINT32_MAX; assert(!plan.Initialize(bad));
 bad=writes; bad[0].descriptorType=DescriptorType::eInlineUniformBlock; assert(!plan.Initialize(bad));
 assert(!plan.Initialize({})); assert(!plan.Pack({},packet));
 std::array<DescriptorBufferInfo,256> full{};
 WriteDescriptorSet maximum{.descriptorCount=256,.descriptorType=DescriptorType::eStorageBuffer,.pBufferInfo=full.data()};
 assert(plan.Initialize({&maximum,1})); assert(plan.Pack({&maximum,1},packet));
 maximum.descriptorCount=257; assert(!plan.Pack({&maximum,1},packet)); assert(!plan.Initialize({&maximum,1}));
}
''')

    def test_capability_requires_negotiated_api_and_every_entry_point(self):
        profile = (RENDERER / 'vk_capability_profile.h').read_text()
        types = (ROOT / 'funnel-arm/src/common/types.h').as_posix()
        profile = profile.replace('#include "common/types.h"', f'#include "{types}"')
        self.execute(profile + r'''
#include <cassert>
int main() { using namespace Vulkan;
 for(int mask=0;mask<8;++mask) {
  assert(!DescriptorUpdateTemplateAvailable(VulkanApiVersion10,mask&1,mask&2,mask&4));
  // Both legacy Mali 1.1 and current Adreno 1.3 need every core command.
  assert(DescriptorUpdateTemplateAvailable(VulkanApiVersion11,mask&1,mask&2,mask&4)==(mask==7));
  assert(DescriptorUpdateTemplateAvailable(VulkanApiVersion13,mask&1,mask&2,mask&4)==(mask==7));
 }
 assert(!CapabilityProfile{}.descriptor_update_template);
}
''')

    def test_integration_preserves_fresh_allocation_and_bind(self):
        source = (RENDERER / 'vk_pipeline_common.cpp').read_text()
        self.assertIn('"run-enable-allocated-descriptor-template"', source)
        self.assertIn('if (!IsCompute() && template_requested &&', source)
        self.assertIn('GetCapabilityProfile().descriptor_update_template', source)
        self.assertIn('if (!template_updated) instance.GetDevice().updateDescriptorSets(set_writes, {});', source)
        self.assertLess(source.index('desc_heap.Commit(*desc_layout)'), source.index('descriptor_update_plan.Pack'))
        self.assertLess(source.index('descriptor_update_plan.Pack'), source.index('cmdbuf.bindDescriptorSets'))
        self.assertLess(source.index('cmdbuf.pipelineBarrier2'), source.index('descriptor_update_plan.Pack'))
        instance = (RENDERER / 'vk_instance.cpp').read_text()
        self.assertIn('std::min(properties.apiVersion, TargetVulkanApiVersion)', instance)


if __name__ == '__main__':
    unittest.main()
