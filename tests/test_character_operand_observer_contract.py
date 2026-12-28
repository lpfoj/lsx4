"""Check bounded, default-off private observer integration; real retained VS is
validated separately by tools/prepare_character_operand_observer.py."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
ROOT=Path(__file__).resolve().parents[1]

class CharacterOperands(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_rejects_unrelated_module(self):
        header=(ROOT/'funnel-arm/src/shader_recompiler/backend/spirv/character_operand_observer.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
int main(){
 using namespace Shader::Backend::SPIRV;
 std::vector<std::uint32_t> source(8042,0),output{1};
 assert(!ObserveCharacterOperands(source,output));assert(output.empty());
 source.resize(4);assert(!ObserveCharacterOperands(source,output));
 static_assert(CharacterOperandBaseWords*4>8192*16);
 static_assert(CharacterOperandCaptureBytes<1024*1024);
}
''')

    def test_private_one_attempt_lifetime(self):
        renderer=ROOT/'funnel-arm/src/video_core/renderer_vulkan'
        pipeline=(renderer/'vk_graphics_pipeline.cpp').read_text()
        raster=(renderer/'vk_rasterizer.cpp').read_text()
        draw=execution.block(raster,'void Rasterizer::Draw(')
        self.assertIn('run-diagnostic-character-operands',pipeline)
        self.assertIn('maxPerStageDescriptorStorageBuffers',pipeline)
        self.assertIn('if (request_character_operands && position_observer_layout)',pipeline)
        self.assertIn('!character_operands_spent && regs.num_indices == 3255',draw)
        self.assertIn('if (character_operand_capture) character_operands_spent = true;',draw)
        self.assertIn('capture = position_capture, epoch, sequence, position_bytes, character_operand_capture',draw)
        self.assertIn('std::fopen(path, "wbx")',draw)
        observer=(ROOT/'funnel-arm/src/shader_recompiler/backend/spirv/character_operand_observer.h').read_text()
        self.assertIn('source.size() != 8042',observer)
        self.assertIn('hash != 0x802b77ff861cb0afULL',observer)
        self.assertIn('Emit(helper,229',observer)
        self.assertIn('Emit(helper,174',observer)
        self.assertIn('Emit(helper,176',observer)

if __name__=='__main__':unittest.main()
