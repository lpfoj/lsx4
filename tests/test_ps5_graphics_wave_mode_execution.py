"""Execute the real current PS5 stage wave-mode contract, not an RSRC guess."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class GraphicsWaveModeExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_stage_specific_wave_controls_and_cache_identity(self):
        header = (ROOT/'src/executor/ps5_desktop/gen5_shader_abi.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main() {
 // Exact Astro capture: VGT_SHADER_STAGES_EN=02002000 is a 64-lane VS.
 assert(Gen5VertexWaveSize(0x02002000)==64);
 assert(Gen5VertexWaveSize(0x02402000)==32);
 assert(Gen5VertexWaveSize(0x40000000)==64);
 assert(Gen5VertexWaveSize(0x00008000)==64);
 // PS_W32_EN is independent of the VS and of a PGM_RSRC1 bit.
 assert(Gen5PixelWaveSize(2)==64);
 assert(Gen5PixelWaveSize(0x8002)==32);
 assert(Gen5PixelWaveSize(0x00400002)==64);
 assert(Gen5PixelWaveSize(0x40000002)==64);
}
''')
        runtime = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        stage = runtime[runtime.index('const auto probe_graphics_stage ='):]
        stage = stage[:stage.index('const auto vertex_address =')]
        self.assertIn('!cx_registers.contains(wave_control_register)', stage)
        self.assertIn('hash_vertex_word(graphics_wave_size)', stage)
        self.assertIn('request.wave_size = graphics_wave_size;', stage)
        self.assertNotIn('(rsrc1 & UINT32_C(0x40000000))', stage)
        self.assertLess(stage.index('hash_vertex_word(graphics_wave_size)'),
                        stage.index('graphics_probe_cache.Find(cache_key)'))


if __name__ == '__main__':
    unittest.main()
