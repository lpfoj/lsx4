"""The optional image evidence must not become a renderer workaround."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'funnel-arm/src/video_core/texture_cache/texture_cache.cpp'


class ContentImageDiagnostic(unittest.TestCase):
    def test_scope_budget_and_completed_readback(self):
        source = SOURCE.read_text(encoding='utf-8')
        function = source.split('void TextureCache::ExecutorGpuContentProbe(', 1)[1]
        function = function.split('\n#else', 1)[0]
        completed = function.index('scheduler.Finish(')


        dumped = function.index('static std::atomic<u32> dumped_probe_images')
        self.assertLess(completed, dumped)
        self.assertLess(completed, function.index('reinterpret_cast<const u8*>(download)'))
        self.assertLess(completed, function.index('ExecutorDumpRtPpm(path, bytes,'))
        self.assertIn('static const bool dump_probe_images = Common::TitleScopedOptimizationMarkerEnabled(\n'
                      '        "run-diagnostic-gpu-content-images")', function)
        block = function[dumped:function.index('const u64 content_hash')]
        for guard in ('config.enabled && dump_probe_images && color_draw_role && rgba8',
                      'depth == 1 && layers == 1',
                      'fetch_add(1, std::memory_order_relaxed) < 8',
                      'static_cast<int>(::getpid())',
                      'image.info.pitch * bpp, bpp, true'):
            self.assertIn(guard, block)
        self.assertNotIn('return;', block)
        self.assertNotIn('executor_replay_color_target', block)

    def test_exclusive_new_files_preserve_old_dump_callers(self):
        source = SOURCE.read_text(encoding='utf-8')
        self.assertIn('u32 bpp, bool exclusive = false)', source)
        self.assertIn('std::fopen(path, exclusive ? "wbx" : "wb")', source)


if __name__ == '__main__':
    unittest.main()
