"""Coordinate input vectors must dominate samples after conditional/zero-trip loops."""
from pathlib import Path
import unittest
from test_exact_snapshot_retry_execution import ExactSnapshotRetry, block

ROOT = Path(__file__).resolve().parents[1]
SPIRV = ROOT / 'funnel-arm/src/shader_recompiler/backend/spirv'


class CoordinateInputDominance(unittest.TestCase):
    execute = ExactSnapshotRetry.execute

    def test_production_entry_loads_only_safe_vector_inputs(self):
        source = (SPIRV / 'spirv_emit_context.cpp').read_text()
        preload = block(source, '    for (std::size_t index = 0; index < input_params.size();')
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
using Id=uint32_t;
struct Param {Id id=0; bool is_array=false,is_loaded=false,is_integer=false; unsigned num_components=0;};
int main() {
 std::array<Param,32> input_params{};
 std::array<Id,32> input_param_values{};
 std::array<Id,5> F32{0,11,12,13,14};
 std::array<unsigned,32> emitted_block{};
 unsigned block_id=0,loads=0;
 const auto load=[&](Id variable,Id type)->Id {
  if(!variable) return 0;
  assert(type>=12 && type<=14); emitted_block.at(variable)=block_id;
  ++loads; return variable+100;
 };
 input_params[1]={1,false,false,false,2};
 input_params[2]={2,false,false,false,3};
 input_params[3]={3,false,false,false,4};
 input_params[4]={4,true,false,false,4};
 input_params[5]={5,false,true,false,4};
 input_params[6]={6,false,false,true,4};
 input_params[7]={7,false,false,false,1};
 input_params[8]={8,false,false,false,5};
 input_params[9]={0,false,false,false,4};
''' + preload + r'''
 assert(loads==3);
 // Both a loop body and its exit use entry definitions, even for zero trips.
 for(unsigned trip_count: {0u,1u,3u}) {
  for(unsigned i=0;i<trip_count;++i) {
   block_id=1; assert(input_param_values[1]==101 && emitted_block[1]==0);
  }
  block_id=2; assert(input_param_values[1]==101 && emitted_block[1]==0);
 }
 for(unsigned i=1;i<=3;++i) assert(input_param_values[i]==i+100);
 for(unsigned i=4;i<input_param_values.size();++i) assert(input_param_values[i]==0);
 assert(loads==3);
}
''')

    def test_production_does_not_create_cross_block_values_at_first_use(self):
        image = (SPIRV / 'emit_spirv_image.cpp').read_text()
        function = block(image, 'CoordinateVectorLane GetAttributeVectorLane(')
        self.assertNotIn('ctx.OpLoad(', function)
        self.assertIn('if (!Sirit::ValidId(*vector))', function)
        emit = (SPIRV / 'emit_spirv.cpp').read_text()
        traverse = block(emit, 'void Traverse(')
        self.assertEqual(traverse.count('ctx.LoadBuiltInVectorInputs();'), 1)
        self.assertLess(traverse.index('if (std::exchange(is_entry_block, false))'),
                        traverse.index('ctx.LoadBuiltInVectorInputs();'))
        self.assertLess(traverse.index('ctx.LoadBuiltInVectorInputs();'),
                        traverse.index('EmitInst(ctx, &inst);'))

    def test_old_invalid_shader_cache_is_not_reused(self):
        cache = (ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_pipeline_serialization.cpp').read_text()
        self.assertIn('ShaderBinaryVersion = 45u;', cache)
        self.assertIn('AppendIdentityInteger(identity, Serialization::ShaderBinaryVersion)', cache)


if __name__ == '__main__':
    unittest.main()
