"""Native-only opt-in upload policy; original allocator/coherence/fallback retained."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]

class CachedUploads(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_policy_preserves_both_legacy_and_disabled_routes(self):
        header=(ROOT/'src/executor/ps5_desktop/gen5_host_memory_policy.h').as_posix()
        self.execute('#include "'+header+'"\n#include <cassert>\n#include <initializer_list>\n'+r'''
int main() {
 using Lsx4::Ps5Desktop::Gen5PreferCachedHostBuffer;
 for(bool native:{false,true})for(bool old:{false,true})for(bool candidate:{false,true})
  assert(Gen5PreferCachedHostBuffer(native,old,candidate)==(old||(native&&candidate)));
 static_assert(!Gen5PreferCachedHostBuffer(false,false,true));
 static_assert(!Gen5PreferCachedHostBuffer(true,false,false));
 static_assert(Gen5PreferCachedHostBuffer(true,false,true));
}
''')

    def test_actual_consumers_use_preference_in_pool_key_and_allocator(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        for name, native in (('bool ExecuteVulkanGen5ComputeBuffers(', 'native_ps5_layout'),
                             ('bool ExecuteVulkanGen5ComputeImages(', 'native_ps5_layout'),
                             ('bool ExecuteVulkanGen5Graphics(', 'draw.native_raster_domain')):
            body=execution.block(source,name)
            self.assertIn('Gen5PreferCachedHostBuffer('+native,body)
            self.assertIn('presenter.cached_upload_diagnostic',body)
            self.assertIn('prefer_cached',body)
            self.assertIn('RecordGen5CachedUpload(',body)
            self.assertIn('InitializeGen5MappedUpload(',body)
            self.assertIn('SubmitCommandBuffersAndRetire(',body)
        runtime=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        self.assertIn('&GpuGuestMemoryContext::Write, &gpu_memory,native_queue)',runtime)
        self.assertIn('bool native_ps5_layout = false',
                      (ROOT/'src/executor/ps5_desktop/vulkan_presenter.h').read_text())
        self.assertNotIn('diag-ps5-cached-uploads',
                         (ROOT/'src/executor/native_runtime_api.cpp').read_text())
        allocator=execution.block(source,'VkResult AllocateGen5HostMemory(')
        for invariant in ('VK_MEMORY_PROPERTY_HOST_COHERENT_BIT','requirements.memoryTypeBits',
                          '!presenter.gen5_cached_readback_disabled','return allocate(original)'):
            self.assertIn(invariant,allocator)
