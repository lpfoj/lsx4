"""Execute the production scalar merge: stable phi identity across late backedges."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'third_party/gen5_shader_translator/src/graphics/shader/recompiler/ScalarProvenance.cpp'

class ScalarPhiFixedPoint(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_late_equal_inputs_and_self_edge_do_not_oscillate(self):
        text = SOURCE.read_text(encoding='utf-8')
        merge = execution.block(text, 'const auto  merge =') + ';'
        self.execute(r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <vector>
enum class ScalarValueOp {Undefined, Unknown, Constant, Phi};
struct ScalarValue {ScalarValueOp op; uint32_t pc=0;std::vector<uint32_t> phi_args;};
struct ScalarProvenance {static constexpr uint32_t Undefined=0,Unknown=1;
 std::vector<ScalarValue> values{{ScalarValueOp::Undefined},{ScalarValueOp::Unknown},
 {ScalarValueOp::Constant},{ScalarValueOp::Constant}};};
struct State {uint32_t value=0;};
struct Block {uint32_t start_pc=0x3f30;std::vector<uint32_t> predecessors{0,1};};
int main(){ScalarProvenance m_graph; Block block; std::array<State,2> m_exit;
 auto AddValue=[&](ScalarValue value){m_graph.values.push_back(value);return uint32_t(m_graph.values.size()-1);};
''' + merge + r'''
 auto from=[](uint32_t,const State& state){return state.value;};
 uint32_t phi=0;
 // A single initial definition needs no phi and preserves value numbering.
 m_exit={State{2},State{0}};
 assert(merge(0,from,&phi)==2&&phi==0);
 // A late, different predecessor creates one merge identity.
 m_exit={State{2},State{3}};
 auto stable=merge(0,from,&phi);assert(stable==phi&&stable>=4);
 assert(m_graph.values[phi].phi_args==std::vector<uint32_t>({2,3}));
 // Inputs become identical while older states are still circulating.
 m_exit={State{2},State{2}};
 assert(merge(0,from,&phi)==stable);
 assert(m_graph.values[phi].phi_args==std::vector<uint32_t>({2}));
 for(int n=0;n<100;++n){m_exit={State{2},State{stable}};
  assert(merge(0,from,&phi)==stable);
  assert(m_graph.values[phi].phi_args==std::vector<uint32_t>({2}));}
 // Self-only iteration carries previous real reaching definitions, not empty phi.
 m_exit={State{stable},State{stable}};
 assert(merge(0,from,&phi)==stable);
 assert(m_graph.values[phi].phi_args==std::vector<uint32_t>({2}));
 // Unknown must not be silently omitted / promoted to the known constant.
 m_exit={State{1},State{2}};assert(merge(0,from,&phi)==stable);
 assert(m_graph.values[phi].phi_args==std::vector<uint32_t>({1,2}));
 // A genuinely cyclic expression ID distinct from phi remains in its arguments.
 uint32_t cyclic=AddValue({ScalarValueOp::Phi,9,{stable}});
 m_exit={State{2},State{cyclic}};assert(merge(0,from,&phi)==stable);
 assert(m_graph.values[phi].phi_args==std::vector<uint32_t>({2,cyclic}));
 assert(m_graph.values.size()==6);
}
''')

if __name__ == '__main__': unittest.main()
