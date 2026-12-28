"""Original swapchain acquire wait->layout transition dependency; no FPS claim."""
from pathlib import Path
import unittest
from tests import test_ps5_pending_retile_wiring_execution as native
from tests import test_ps5_gpu_content_ps4_isolation_execution as isolation

BASE=Path(__file__).resolve().parents[1]/'src/executor/ps5_desktop'


class SwapchainAcquire(unittest.TestCase):
    execute=native.PendingRetileWiring.execute

    def test_actual_stage_covers_acquire_before_any_swapchain_write(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+(BASE/'gen5_swapchain_acquire.h').as_posix()+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){static_assert(Gen5SwapchainAcquireSourceStage()==VK_PIPELINE_STAGE_ALL_COMMANDS_BIT);
 // ALL_COMMANDS is the semantic union of all queue stages, not a bitwise
 // OR of individual stage bits. No HOST stage or optional extension required.
 assert(Gen5SwapchainAcquireSourceStage()!=VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT);
 assert(!(Gen5SwapchainAcquireSourceStage()&VK_PIPELINE_STAGE_HOST_BIT));
}
''')

    def test_every_actual_acquired_layout_transition_uses_source_dependency_and_original_wait(self):
        source=(BASE/'vulkan_presenter.cpp').read_text()
        self.assertEqual(source.count('Gen5SwapchainAcquireSourceStage(),'),4)


        offset=0
        for _ in range(4):
            offset=source.index('Gen5SwapchainAcquireSourceStage(),',offset)
            before=source[max(0,offset-330):offset]
            self.assertIn('presenter.swapchain_images[',before)
            self.assertIn('VK_IMAGE_LAYOUT_UNDEFINED',before)
            self.assertIn('#if defined(LSX4_PS5_DESKTOP_PATH)',before)
            after=source[offset:offset+170]
            self.assertIn('#else',after)
            self.assertIn('VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT',after)
            offset+=len('Gen5SwapchainAcquireSourceStage(),')
        self.assertEqual(source.count('auto result = vkAcquireNextImageKHR('),2)
        self.assertEqual(source.count('result = vkAcquireNextImageKHR('),3)
        self.assertIn('&presenter.acquired,\n        &WaitStage,',source)
        self.assertIn('1, &presenter.acquired, &WaitStage,',source)
        self.assertIn('1,\n        &rendered};',source)

    def test_ps4_tokens_and_default_uploads_are_unchanged(self):
        pre=isolation.GpuContentPs4Isolation()
        before=Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-sons-r33-20261028\before')
        self.assertFalse(pre.preprocess((BASE/'gen5_swapchain_acquire.h').read_text()))
        if before.exists():
            self.assertEqual(pre.preprocess((before/'vulkan_presenter.cpp').read_text()),
                             pre.preprocess((BASE/'vulkan_presenter.cpp').read_text()))
        source=(BASE/'vulkan_presenter.cpp').read_text()
        self.assertNotIn('native_depth_clears[plane]',pre.preprocess(source))
        if 'native_depth_clears[plane]' in source:
            self.assertIn('if (presenter.reference_combat_flow && defer_depth &&',source)
        self.assertIn('depth_htile.stencil_value : depth_htile.depth_bits,\n                    false)',source)


if __name__=='__main__':unittest.main()
