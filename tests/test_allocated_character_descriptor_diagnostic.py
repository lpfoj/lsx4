"""The causal A/B must remain scoped, opt-in, and use the existing owned route."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class AllocatedCharacterDescriptorDiagnostic(unittest.TestCase):
    def test_scope_and_existing_fallback(self):
        src = (ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_graphics_pipeline.cpp').read_text()
        start = src.index('    uses_push_descriptors =\n')
        end = src.index('    const auto flags =', start)
        part = src[start:end]
        self.assertIn('instance.IsPushDescriptorSupported()', part)
        self.assertIn('binding <= instance.MaxPushDescriptors()', part)
        self.assertIn('#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)', part)
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled(', part)
        self.assertIn('"run-diagnostic-allocated-graphics-descriptors"', part)
        self.assertIn('if (allocated_descriptor_diagnostic) uses_push_descriptors = false;', part)
        common = (ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_pipeline_common.cpp').read_text()
        self.assertIn('desc_heap.Commit(*desc_layout)', common)
        self.assertIn('instance.GetDevice().updateDescriptorSets(set_writes, {})', common)

    def test_trace_has_lifetime_and_armed_limits(self):
        src = (ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_rasterizer.cpp').read_text()
        begin = src.index('    static const bool character_descriptor_trace =')
        end = src.index('    pipeline->BindResources(', begin)
        part = src[begin:end]
        self.assertIn('!character_descriptor_trace_spent', part)
        self.assertIn('LateFrameCaptureActive()', part)
        self.assertIn('regs.num_indices == 3255', part)
        self.assertIn('const auto& info = *write.pBufferInfo', part)
        self.assertNotIn('Finish(', part)
        self.assertNotIn('ObtainBuffer(', part)


if __name__ == '__main__':
    unittest.main()
