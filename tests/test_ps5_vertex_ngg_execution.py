"""Execute the production PS5 vertex system-register prologue, not a replica."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
EMITTER = ROOT / 'third_party/gen5_shader_translator/src/graphics/shader/recompiler/spirvEmitter'


class VertexNggExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_actual_vertex_prologue_wave32_wave64_and_stage_isolation(self):
        production = (EMITTER / 'spirvEmitterControlFlow.cpp').read_text()
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <initializer_list>
#include <vector>
enum class ShaderType {Vertex, Pixel, Compute};
namespace IR {
enum class RegisterFile {Scalar, Vector};
struct Register {RegisterFile file; uint32_t index;};
enum class StageInputKind {VertexIndex, InstanceIndex};
}
constexpr uint32_t OpStore = 62;
struct Builder {
 std::vector<std::array<uint32_t,3>> stores;
 void AddFunction(std::initializer_list<uint32_t> instruction) {
  assert(instruction.size()==3); auto p=instruction.begin();
  stores.push_back({p[0],p[1],p[2]});
 }
};
struct EmitterState {
 ShaderType stage=ShaderType::Vertex; uint32_t wave_size=64;
 std::array<uint32_t,16> scalar{},vector{};
 Builder builder;
};
uint32_t PointerForRegister(EmitterState& s, IR::Register r) {
 return (r.file==IR::RegisterFile::Scalar?s.scalar:s.vector).at(r.index);
}
uint32_t ConstantU32(EmitterState&, uint32_t value){return value;}
uint32_t EmitInputScalarU32(EmitterState&, IR::StageInputKind kind) {
 return kind==IR::StageInputKind::VertexIndex?17:4;
}
''' + execution.block(production, 'void EmitVertexInputRegisters(') + r'''
int main() {
 for (uint32_t wave : {32u,64u}) {
  EmitterState s; s.wave_size=wave;
  s.scalar[2]=102; s.scalar[3]=103; s.scalar[8]=108;
  s.vector[5]=205; s.vector[8]=208;
  EmitVertexInputRegisters(s);
  assert(s.builder.stores.size()==4);
  assert((s.builder.stores[0]==std::array<uint32_t,3>{OpStore,102,wave<<12}));
  assert((s.builder.stores[1]==std::array<uint32_t,3>{OpStore,103,(1u<<28)|wave}));
  assert((s.builder.stores[2]==std::array<uint32_t,3>{OpStore,205,17}));
  assert((s.builder.stores[3]==std::array<uint32_t,3>{OpStore,208,4}));
  // No write to the user-data bank, parameter exports, or primitive count.
  for(auto i:s.builder.stores) assert(i[1]!=108);
  assert((s.builder.stores[1][2]&0xff)==wave);
  assert(((s.builder.stores[1][2]>>8)&0xff)==0);
  for(auto stage:{ShaderType::Pixel,ShaderType::Compute}) {
   s.stage=stage; s.builder.stores.clear(); EmitVertexInputRegisters(s);
   assert(s.builder.stores.empty());
  }
 }
 EmitterState absent; EmitVertexInputRegisters(absent);
 assert(absent.builder.stores.empty());
 absent.scalar[3]=103; EmitVertexInputRegisters(absent);
 assert(absent.builder.stores.size()==1 && absent.builder.stores[0][1]==103);
}
''')


if __name__ == '__main__':
    unittest.main()
