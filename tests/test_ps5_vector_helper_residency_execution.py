"""Production admission/isolation and error-publication contracts for PS5-only local SIMD pins."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / 'src/executor/dynamic_translation/retiring_execution_core.cpp'

class VectorHelperResidency(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_exact_supported_footprints_and_disabled_control(self):
        source = CORE.read_text()
        gate = execution.block(source, 'const auto is_ps5_resident_vector_helper =') + ';'
        self.execute(r'''
#include <array>
#include <cassert>
enum {X86_INSTRUCTION_ENCODING_VEX=1,X86_OPERAND_TYPE_MEMORY=2};
enum X86Mnemonic {X86_MNEMONIC_VMOVNTPS,X86_MNEMONIC_VPSLLVD,
 X86_MNEMONIC_VPSRLVD,X86_MNEMONIC_VPSRAVD,X86_MNEMONIC_VPERMILPS,Other};
struct Operand {unsigned type=1,size=256,reg=0;};
struct LsxDecodedOp {bool can_execute_vector=true;unsigned operand_count=3,mnemonic=0;
 struct {unsigned encoding=1,address_width=64;}decoded;std::array<Operand,4>operands;};
bool IsXmmOperand(const Operand& o) {return o.type==1&&o.reg<16;}
int main(){
 bool ps5_vector_helper_residency=true;
''' + gate + r'''
 for(unsigned width:{128u,256u})for(unsigned kind=0;kind<5;++kind){
  LsxDecodedOp ir;ir.mnemonic=kind;for(auto& o:ir.operands)o.size=width;
  if(kind==X86_MNEMONIC_VMOVNTPS){ir.operand_count=2;ir.operands[0].type=2;}
  else if(kind!=X86_MNEMONIC_VPERMILPS)ir.operands[2].type=2;
  assert(is_ps5_resident_vector_helper(ir));
  ps5_vector_helper_residency=false;assert(!is_ps5_resident_vector_helper(ir));ps5_vector_helper_residency=true;
  auto bad=ir;bad.mnemonic=Other;assert(!is_ps5_resident_vector_helper(bad));
  bad=ir;bad.decoded.encoding=0;assert(!is_ps5_resident_vector_helper(bad));
  bad=ir;bad.decoded.address_width=16;assert(!is_ps5_resident_vector_helper(bad));
  bad=ir;bad.can_execute_vector=false;assert(!is_ps5_resident_vector_helper(bad));
  bad=ir;bad.operand_count=4;assert(!is_ps5_resident_vector_helper(bad));
  bad=ir;bad.operands[1].size=64;assert(!is_ps5_resident_vector_helper(bad));
  if(kind!=X86_MNEMONIC_VMOVNTPS){
   bad=ir;bad.operands[2].size=64;assert(!is_ps5_resident_vector_helper(bad));
   bad=ir;bad.operands[0].type=2;assert(!is_ps5_resident_vector_helper(bad));
   bad=ir;bad.operands[2].type=kind==X86_MNEMONIC_VPERMILPS?2:1;
   assert(!is_ps5_resident_vector_helper(bad));
  }
 }
}
''')
        position = source.index(gate)
        self.assertGreater(source.rfind('#if defined(LSX4_PS5_DESKTOP_PATH)', 0, position),
                           source.rfind('#endif', 0, position))

    def test_checked_helper_and_error_reload_precede_exit(self):
        source = CORE.read_text()
        body = execution.block(source, 'if (is_ps5_resident_vector_helper(ir)) {')
        self.assertIn('emit_publish_fault_ir(ir, true)', body)
        self.assertIn('&ExecutePs5ResidentVectorHelper', body)
        self.assertLess(body.index('emit_reload_register_caches();'), body.index('code->b(scalar_semantic_exit);'))
        self.assertIn('emit_reload_vector_cache_mask(generic_vector_def_masks[i])', body)
        helper = execution.block(source, 'LSX4_JIT_PRESERVE_ALL_ABI std::uint64_t ExecutePs5ResidentVectorHelper(')
        self.assertIn('return ExecuteNativeSimdSemanticInstruction(state, ir);', helper)
        self.assertNotIn('CopyBytes', helper)
        self.assertIn('JitPs5VectorHelperResidencyEnabled() ? UINT64_C(0x5053355648430001)', source)

        self.assertIn('generic_gpr_cache_eligible = false;', source)
        self.assertIn('*generic_local_backedge_index < generic_vector_cache_instruction_limit', source)

    def test_scope_refuses_untitled_and_global_markers(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        hook = execution.block(source, 'extern "C" bool executor_lsx4_ps5_runtime_vector_helper_residency_enabled()')
        self.assertIn('g_ps5_marker_title_ready.load(std::memory_order_acquire)', hook)
        self.assertIn('Ps5TitleScopedDiagnosticEnabled(', hook)
        self.assertIn('diag-ps5-vector-helper-residency-scoped', hook)
        scope = execution.block(source, 'bool Ps5TitleScopedDiagnosticEnabled(')
        self.assertIn('!Ps5MarkerAppliesToTitle(marker.c_str(), {})', scope)
        self.assertIn('Ps5MarkerAppliesToTitle(marker.c_str(), g_ps5_marker_title)', scope)

if __name__ == '__main__':
    unittest.main()
