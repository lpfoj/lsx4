"""Execute the production driver-cache lifetime/budget/fallback policy."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'


class GraphicsArtifacts(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_lifetime_rotation_and_failure_preserve_uncached_path(self):
        source = SOURCE.read_text()
        function = execution.block(source, 'VkPipelineCache UseGen5GraphicsPipelineArtifacts(')
        self.execute(r'''
#include <cassert>
#include <cstddef>
#include <cstdint>
using VkPipelineCache=std::uint64_t;
constexpr int VK_SUCCESS=0, VK_STRUCTURE_TYPE_PIPELINE_CACHE_CREATE_INFO=17;
constexpr VkPipelineCache VK_NULL_HANDLE=0;
struct VkPipelineCacheCreateInfo {int type;void* next;unsigned flags;std::size_t size;void* data;};
struct Presenter {int device=7;VkPipelineCache gen5_graphics_artifacts{};
 unsigned gen5_graphics_artifact_uses{};bool gen5_graphics_artifacts_attempted{};};
unsigned creates=0,destroys=0,queries=0,logs=0; int failure=0,query_failure=0;
std::size_t reported_bytes=1024;
int vkCreatePipelineCache(int device,const VkPipelineCacheCreateInfo* info,void*,VkPipelineCache* out){
 assert(device==7&&info->flags==0&&info->size==0&&!info->data&&!info->next);
 ++creates;if(failure)return failure;*out=100+creates;return VK_SUCCESS;
}
void vkDestroyPipelineCache(int device,VkPipelineCache handle,void*){
 assert(device==7&&handle);++destroys;
}
int vkGetPipelineCacheData(int device,VkPipelineCache handle,std::size_t* bytes,void* data){
 assert(device==7&&handle&&!data);++queries;*bytes=reported_bytes;return query_failure;
}
void LogFailure(const char*,int){++logs;}
''' + function + r'''
int main(){
 Presenter p;
 auto first=UseGen5GraphicsPipelineArtifacts(p);assert(first&&creates==1&&destroys==0);
 for(unsigned i=1;i<4096;++i) assert(UseGen5GraphicsPipelineArtifacts(p)==first);
 assert(creates==1&&destroys==0&&p.gen5_graphics_artifact_uses==32&&queries>100);
 // A successful bound measurement retains useful compiler data, including at
 // the exact budget. Neither age nor repeated identical builds invalidates it.
 reported_bytes=32u*1024u*1024u;
 assert(UseGen5GraphicsPipelineArtifacts(p)==first&&destroys==0);
 // Transient failed size queries do not immediately flush the cache; a later
 // successful bounded observation resets the fallback age even at its limit.
 query_failure=-1;p.gen5_graphics_artifact_uses=480;
 assert(UseGen5GraphicsPipelineArtifacts(p)==first&&destroys==0);
 query_failure=0;p.gen5_graphics_artifact_uses=512;
 assert(UseGen5GraphicsPipelineArtifacts(p)==first&&p.gen5_graphics_artifact_uses==1);
 p.gen5_graphics_artifact_uses=32;
 reported_bytes=32u*1024u*1024u+1;
 auto second=UseGen5GraphicsPipelineArtifacts(p);assert(second!=first&&destroys==1&&creates==2);
 for(unsigned i=1;i<32;++i)assert(UseGen5GraphicsPipelineArtifacts(p)==second);
 reported_bytes=32u*1024u*1024u+1;
 auto third=UseGen5GraphicsPipelineArtifacts(p);assert(third!=second&&destroys==2);
 for(unsigned i=1;i<32;++i)UseGen5GraphicsPipelineArtifacts(p);
 query_failure=-1;assert(UseGen5GraphicsPipelineArtifacts(p)==third);assert(destroys==2);
 p.gen5_graphics_artifact_uses=512;failure=-2;
 assert(UseGen5GraphicsPipelineArtifacts(p)==0&&destroys==3&&logs==1);
 const auto attempts=creates;
 for(unsigned i=0;i<2000;++i)assert(UseGen5GraphicsPipelineArtifacts(p)==0);
 assert(creates==attempts); // Failed cache allocation must not stop or spam draws.
 Presenter recreated;failure=0;assert(UseGen5GraphicsPipelineArtifacts(recreated)!=0);
}
''')

    def test_only_full_graphics_consumer_and_device_owner(self):
        source = SOURCE.read_text()
        graphics = execution.block(source, 'bool ExecuteVulkanGen5Graphics(')
        self.assertEqual(source.count('UseGen5GraphicsPipelineArtifacts(presenter)'), 1)
        self.assertIn('presenter.device, UseGen5GraphicsPipelineArtifacts(presenter), 1,', graphics)
        self.assertLess(graphics.index('const std::lock_guard lock{g_mutex}'),
                        graphics.index('UseGen5GraphicsPipelineArtifacts(presenter)'))
        teardown = execution.block(source, 'void DestroyPresenter(')
        self.assertLess(teardown.index('vkDestroyPipelineCache('), teardown.index('vkDestroyDevice('))
        self.assertIn('presenter = {};', teardown)


if __name__ == '__main__':
    unittest.main()
