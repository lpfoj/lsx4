"""Execute restored binding admission, including the observed TLOU overlap."""
from pathlib import Path
import unittest
from tests.test_exact_snapshot_retry_execution import ExactSnapshotRetry, block

ROOT = Path(__file__).resolve().parents[1]
VK = ROOT / 'funnel-arm/src/video_core/renderer_vulkan'


class SerializedBindings(unittest.TestCase):
    execute = ExactSnapshotRetry.execute

    def test_binding_layout_admission(self):
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <vector>
#include "HEADER"
struct Info { std::vector<int> buffers,images,samplers; };
struct Start { uint32_t unified,buffer,user_data; };
struct Support { std::vector<uint8_t> storage_buffers; std::vector<uint32_t> image_bindings; };
int main() {
 Info fs{{0},std::vector<int>(10),{0,0}}, vs{std::vector<int>(4),{}, {}};
 std::array<const Info*,6> stages{&fs,nullptr,nullptr,&vs,nullptr,nullptr};
 std::array<Start,6> starts{}; starts[3]={13,1,2};
 Support support{std::vector<uint8_t>(5,1),std::vector<uint32_t>(10,1)};
 auto valid=[&]{return Vulkan::SerializedGraphicsBindingsMatch(stages,starts,support);};
 assert(valid());
 starts[3].unified=12; assert(!valid()); // Captured failing warmup: sampler/SSBO overlap.
 starts[3].unified=14; assert(!valid()); // A gap also disagrees with descriptor layout.
 starts[3].unified=13; starts[3].buffer=2; assert(!valid());
 starts[3].buffer=1; assert(valid());
 support.image_bindings[0]=2; assert(!valid());
 starts[3].unified=14; assert(valid()); // Descriptor arrays advance the full range.
 support.image_bindings[0]=0; assert(!valid());
 support.image_bindings[0]=1; starts[3].unified=13;
 support.storage_buffers.pop_back(); assert(!valid());
 support.storage_buffers.push_back(1); support.storage_buffers.push_back(1); assert(!valid());
 support.storage_buffers.pop_back(); support.image_bindings.pop_back(); assert(!valid());
 support.image_bindings.push_back(1); support.image_bindings.push_back(1); assert(!valid());
 support.image_bindings.pop_back(); assert(valid());
 support.image_bindings[0]=0xffffffffu; assert(!valid());
 std::array<const Info*,0> empty_stages{}; std::array<Start,0> empty_starts{};
 assert(Vulkan::SerializedGraphicsBindingsMatch(empty_stages,empty_starts,Support{}));
 assert(!Vulkan::SerializedGraphicsBindingsMatch(stages,empty_starts,support));
}
'''.replace('HEADER', (VK / 'serialized_graphics_bindings.h').as_posix()))

    def test_both_restore_paths_fail_as_cache_miss_before_pipeline_build(self):
        text = (VK / 'vk_pipeline_serialization.cpp').read_text()
        sync = block(text, 'bool PipelineCache::LoadGraphicsPipeline(')
        async_body = block(text, 'bool PipelineCache::LoadIsolatedWarmUpPipeline(')
        for body, marker in ((sync, 'SerializedGraphicsBindingsMatch(infos'),
                             (async_body, 'SerializedGraphicsBindingsMatch(warm_infos')):
            self.assertLess(body.index(marker), body.index('std::make_unique<GraphicsPipeline>'))
            guard = block(body, 'if (!' + marker)
            self.assertIn('return false;', guard)
            self.assertNotIn('RecordInvalid', guard)
            self.assertNotIn('graphics_pipelines', guard)
        self.assertIn('&restored_bindings[stage_idx]', sync)
        self.assertIn('warm_bindings[stage] = spec.start;', async_body)


if __name__ == '__main__':
    unittest.main()
