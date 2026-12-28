"""Core feature negotiation is supported+requested, never GPU/title hardcoded."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT=Path(__file__).resolve().parents[1]

class CoreBufferRobustness(unittest.TestCase):
    execute=support.ExactSnapshotRetry.execute
    def test_actual_capability_truth_table(self):
        header=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_capability_profile.h').read_text()
        helper=support.block(header,'constexpr bool CoreRobustBufferAccessAvailable(')
        self.execute('#include <cassert>\n#include <initializer_list>\n'+helper+r'''
int main(){for(bool supported:{false,true})for(bool requested:{false,true})
 assert(CoreRobustBufferAccessAvailable(supported,requested)==(supported&&requested));}
'''.replace('#include <cassert>',''))
    def test_existing_software_bounds_and_default_off_wiring(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        start=source.index('    const bool robust_buffers_requested =')
        body=source[start:source.index('#endif',start)]
        self.assertIn('"diag-ps5-robust-buffer-access-scoped"',body)
        self.assertIn('CoreRobustBufferAccessAvailable(',body)
        self.assertIn('supported_features.robustBufferAccess != VK_FALSE',body)
        self.assertIn('software-bounds-retained=1',body)
        self.assertNotIn('PPSA',body)
        self.assertNotIn('vendorID',body)
        self.assertIn('vertex-fetch-index-range',source)
        self.assertIn('descriptor_dword_count',source)

if __name__=='__main__':unittest.main()
