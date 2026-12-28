"""Direct VideoOut diagnostics must not become a presentation workaround."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class DirectFlipCapture(unittest.TestCase):
    def test_queue_owned_title_scoped_boundary(self):
        source = (ROOT / 'funnel-arm/src/core/libraries/videoout/driver.cpp').read_text()
        internal = source.split('void VideoOutDriver::SubmitFlipInternal(', 1)[1]
        block = internal.split('#endif', 1)[0]
        for guard in ('#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)',
                      'Common::TitleScopedOptimizationMarkerEnabled(',
                      '"run-diagnostic-direct-flip-capture"',
                      'direct_frame_capture && !is_eop && liverpool && liverpool->IsGpuThread()',
                      'ConsumeLateFrameArmMarker()',
                      'ArmLateFrameCapture("direct_videoout")',
                      'ExecutorVkJournalFinishFrameCapture(epoch)', 'FinishLateFrameCapture()'):
            self.assertIn(guard, block)
        for mutation in ('return;', 'scheduler.Finish(', 'StoreVoLabel(', 'flip_status.',
                         'SubmitFlipInternal(', 'SendCommand('):
            self.assertNotIn(mutation, block)
        self.assertIn('liverpool->SendCommand([=, this]() { SubmitFlipInternal(', source)
        presets = (ROOT / 'funnel-arm/src/common/title_scoped_optimization_marker.h').read_text()
        self.assertNotIn('run-diagnostic-direct-flip-capture', presets)

    def test_existing_boundary_keeps_its_default(self):
        trace = (ROOT / 'funnel-arm/src/video_core/amdgpu/render_wave_trace.h').read_text()
        self.assertIn('ArmLateFrameCapture(const char* boundary = "patched_flip")', trace)
        liverpool = (ROOT / 'funnel-arm/src/video_core/amdgpu/liverpool.cpp').read_text()
        self.assertIn('RenderWaveTrace::ArmLateFrameCapture()', liverpool)

    def test_metadata_evidence_is_bounded_and_non_mutating(self):
        source = (ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_rasterizer.cpp').read_text()
        block = source.split('if (texture_cache.IsMeta(tsharp.Address())) {', 1)[1]
        block = block.split('#endif', 1)[0]
        self.assertIn('LateFrameCaptureActive()', block)
        self.assertIn('fetch_add(1, std::memory_order_relaxed) < 32', block)
        self.assertIn('[EXECUTOR_GPU_METADATA_BIND]', block)
        self.assertNotIn('continue;', block)
        self.assertNotIn('return', block)


if __name__ == '__main__':
    unittest.main()
