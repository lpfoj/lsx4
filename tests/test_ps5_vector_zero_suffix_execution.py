"""Run production PS5 suffix proof after vector residency stops at a helper."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]

class Ps5VectorZeroSuffix(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_production_suffix_marks_later_ymm_consumers_without_disabling_xmm_only_deferral(self):
        text=(ROOT/'src/executor/dynamic_translation/retiring_execution_core.cpp').read_text(encoding='utf-8')
        fn=execution.block(text,'const auto record_ps5_remaining_vector_access =')+';'
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <vector>
constexpr unsigned X86_OPERAND_TYPE_REGISTER=1,kStateYmm0Offset=0x140;
struct Operand {unsigned type=1;struct{unsigned value;}reg;};
struct Instruction {uint8_t operand_count=0;std::array<Operand,4>operands{};};
int main(){
 struct{std::vector<Instruction>instructions;}block;
 std::array<bool,32>generic_vector_half_explicit_access{};
 size_t generic_vector_cache_instruction_limit=1,generic_scalar_instruction_count=4;
 auto vector_register_state_offset=[](unsigned reg,unsigned& offset,unsigned& width){
  if(reg>=32)return false;
  offset=kStateYmm0Offset+(reg/2)*32;width=(reg&1)?32:16;return true;
 };
 block.instructions.resize(4);
 block.instructions[0].operand_count=1;block.instructions[0].operands[0].reg.value=1;
 // Unhandled helper ends residency analysis; later VEX128 write then YMM store.
 block.instructions[2].operand_count=1;block.instructions[2].operands[0].reg.value=0;
 block.instructions[3].operand_count=2;block.instructions[3].operands[0].type=2;
 block.instructions[3].operands[1].reg.value=1;
''' + fn + r'''
 record_ps5_remaining_vector_access();
 assert(generic_vector_half_explicit_access[0]&&generic_vector_half_explicit_access[1]);
 assert(!generic_vector_half_explicit_access[2]);
 generic_vector_half_explicit_access.fill(false);
 block.instructions[3].operands[1].reg.value=0;
 record_ps5_remaining_vector_access();
 assert(generic_vector_half_explicit_access[0]&&!generic_vector_half_explicit_access[1]);
 generic_vector_half_explicit_access.fill(false);
 generic_vector_cache_instruction_limit=generic_scalar_instruction_count;
 record_ps5_remaining_vector_access();
 for(auto accessed:generic_vector_half_explicit_access)assert(!accessed);
 generic_vector_cache_instruction_limit=1;
 block.instructions[3].operands[1].reg.value=31;
 record_ps5_remaining_vector_access();
 assert(generic_vector_half_explicit_access[30]&&generic_vector_half_explicit_access[31]);
}
''')
        self.assertIn('#if defined(LSX4_PS5_DESKTOP_PATH)\n                // Residency analysis',text)
        self.assertIn('!generic_vector_half_explicit_access[slot]',text)

if __name__=='__main__':unittest.main()
