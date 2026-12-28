"""S_TRAP may fall through only with an explicitly disabled guest handler."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]
GEN5=ROOT / 'third_party/gen5_shader_translator/src/graphics/shader/recompiler'

class ShaderTrapPolicy(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_enabled_unknown_reject_and_disabled_preserves_instruction_layout(self):
        source=(GEN5/'ShaderRecompiler.cpp').read_text(encoding='utf-8')
        policy=execution.block(source,'bool ResolveDisabledShaderTraps(')
        self.execute(r'''
#include <cassert>
#include <cstdint>
#include <optional>
#include <string>
#include <vector>
namespace Decoder {enum class Opcode{SNop,STrap,SEndpgm};
 struct Instruction{Opcode opcode;uint32_t pc,raw,extent,immediate;};
 struct Program{std::vector<Instruction> instructions;};}
''' + policy + r'''
int main(){using O=Decoder::Opcode;
 for(auto state:{std::optional<bool>{},std::optional<bool>{true}}){
  Decoder::Program p{{{O::SNop,0,0xbf800000,4,0},{O::STrap,4,0xbf920001,4,1},
                      {O::SEndpgm,8,0xbf810000,4,0}}};
  std::string error;assert(!ResolveDisabledShaderTraps(p,state,&error));
  assert(p.instructions[1].opcode==O::STrap&&!error.empty());
  assert(!ResolveDisabledShaderTraps(p,state,nullptr));
 }
 Decoder::Program p{{{O::STrap,0,0xbf920001,4,1},{O::STrap,4,0xbf92ffff,4,65535},
                     {O::SEndpgm,8,0xbf810000,4,0}}};
 auto old=p.instructions;assert(ResolveDisabledShaderTraps(p,false,nullptr));
 for(unsigned i=0;i<p.instructions.size();++i){auto a=p.instructions[i],b=old[i];
  assert(a.pc==b.pc&&a.raw==b.raw&&a.extent==b.extent&&a.immediate==b.immediate);
  assert(a.opcode==(i<2?O::SNop:O::SEndpgm));}
 Decoder::Program ordinary{{{O::SNop,0,0xbf800000,4,0},{O::SEndpgm,4,0xbf810000,4,0}}};
 for(auto state:{std::optional<bool>{},std::optional<bool>{true},std::optional<bool>{false}})
  assert(ResolveDisabledShaderTraps(ordinary,state,nullptr));
}
''')
        self.assertLess(source.index('ResolveDisabledShaderTraps(decoded, options.shader_trap_enabled'),
                        source.index('CFG::BuildGraph(decoded, cfg'))

    def test_request_state_uses_actual_compute_trap_present_and_unknown_default(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        self.assertIn('compile_request.shader_trap_enabled =\n                                (compute_rsrc2 & UINT32_C(0x40)) != 0u;',source)
        bridge=(ROOT/'src/executor/ps5_desktop/gen5_compute_recompiler.cpp').read_text(encoding='utf-8')
        self.assertIn('options.shader_trap_enabled = request.shader_trap_enabled;',bridge)
        request=(ROOT/'src/executor/ps5_desktop/gen5_compute_recompiler.h').read_text(encoding='utf-8')
        self.assertIn('std::optional<bool> shader_trap_enabled;',request)
        self.assertIn('{0x12u, Opcode::STrap}',(GEN5/'ScalarAluOps.cpp').read_text(encoding='utf-8'))

if __name__=='__main__': unittest.main()
