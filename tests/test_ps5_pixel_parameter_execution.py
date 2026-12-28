"""Execute the PS5 compiler's actual shared input-location and variable allocation."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
GEN5 = ROOT / 'third_party/gen5_shader_translator/src/graphics/shader'


class PixelParameterExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_shared_export_interpolation_groups_and_bounds(self):
        header = (GEN5 / 'pixelParameterContract.h').as_posix()
        self.execute('#include "' + header + '"\n' + r'''
#include <cassert>
using namespace Libs::Graphics;
int main() {
 std::array<uint32_t,32> settings{};
 settings[0]=3; settings[1]=3; settings[2]=4; settings[3]=3|0x400;
 std::array<uint32_t,4> active{0,1,2,3};
 assert(ResolvePixelParameterLocation(settings,4,active,0)==3);
 assert(ResolvePixelParameterLocation(settings,4,active,1)==3);
 assert(ResolvePixelParameterLocation(settings,4,active,2)==4);
 assert(ResolvePixelParameterLocation(settings,4,active,3)==0);
 // Reserve every original export before allocating the flat/smooth split.
 settings[2]=0;
 assert(ResolvePixelParameterLocation(settings,4,active,3)==1);
 settings[1]|=0x400;
 assert(ResolvePixelParameterLocation(settings,4,active,1)==1);
 assert(ResolvePixelParameterLocation(settings,4,active,3)==1);
 assert(ResolvePixelParameterLocation(settings,33,active,1)==UINT32_MAX);
 std::array<uint32_t,2> invalid{0,32};
 assert(ResolvePixelParameterLocation(settings,4,invalid,0)==UINT32_MAX);
 // Same five-bit mapping as the native compiler, including unrelated flags.
 settings[0]=0x8403;
 assert(ResolvePixelParameterLocation(settings,4,active,0)==3);
 // No split may silently steal a different live VS output when all are used.
 std::array<uint32_t,32> full{};
 for(unsigned i=0;i<32;++i){full[i]=i;settings[i]=i;}
 settings[31]=0x400;
 assert(ResolvePixelParameterLocation(settings,32,full,31)==31);
 assert(ResolvePixelParameterLocation(settings,0,full,31)==31);
 assert(ResolvePixelParameterLocation(settings,0,full,32)==UINT32_MAX);
}
''')

    def test_real_allocation_aliases_only_matching_pixel_groups(self):
        analysis = (GEN5/'recompiler/spirvEmitter/spirvEmitterAnalysis.cpp').read_text()
        module = (GEN5/'recompiler/spirvEmitter/spirvEmitterModule.cpp').read_text()
        header = (GEN5/'pixelParameterContract.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <vector>
#include <stdexcept>
#define EXIT_NOT_IMPLEMENTED(x) do {if(x) throw std::runtime_error("contract");}while(0)
using namespace Libs::Graphics;
enum class ShaderType {Vertex,Pixel,Compute};
namespace IR {enum class StageInputKind {Parameter,Other};}
struct InputBinding {IR::StageInputKind kind;uint32_t location,variable_id=0;};
struct PixelInfo {uint32_t interpolator_settings[32]{};uint32_t input_num=0;};
struct Builder {uint32_t next=10;uint32_t AllocateId(){return next++;}};
struct EmitterState {ShaderType stage=ShaderType::Pixel;PixelInfo* pixel_input_info=nullptr;
 std::vector<InputBinding> inputs;std::vector<uint32_t> interface_variables;
 bool needs_subgroup_local_invocation_id=false;uint32_t subgroup_local_invocation_id_variable=0;Builder builder;};
'''+execution.block(analysis,'uint32_t PixelParameterLocation(')+
execution.block(module,'void AllocateInputVariables(')+r'''
int main(){
 PixelInfo p{};p.input_num=4;p.interpolator_settings[0]=2;p.interpolator_settings[1]=2;
 p.interpolator_settings[2]=2|0x400;p.interpolator_settings[3]=2|0x400;
 EmitterState s;s.pixel_input_info=&p;
 for(unsigned i=0;i<4;++i)s.inputs.push_back({IR::StageInputKind::Parameter,i});
 AllocateInputVariables(s);
 assert(s.inputs[0].variable_id==s.inputs[1].variable_id);
 assert(s.inputs[2].variable_id==s.inputs[3].variable_id);
 assert(s.inputs[0].variable_id!=s.inputs[2].variable_id);
 assert((s.interface_variables==std::vector<uint32_t>{10,11}));
 s.inputs.clear();s.interface_variables.clear();s.stage=ShaderType::Vertex;
 for(unsigned i=0;i<4;++i)s.inputs.push_back({IR::StageInputKind::Parameter,i});
 AllocateInputVariables(s);assert(s.interface_variables.size()==4);
 for(unsigned i=1;i<4;++i)assert(s.inputs[i-1].variable_id!=s.inputs[i].variable_id);
}
''')
        self.assertIn('annotated_inputs', module)
        self.assertIn('declared_inputs', module)
        wrapper = (ROOT/'src/executor/ps5_desktop/gen5_compute_recompiler.cpp').read_text()
        self.assertIn('ResolvePixelParameterLocation(', wrapper)
        self.assertNotIn('input_binding.location] & 0x3fu', wrapper)


if __name__ == '__main__':
    unittest.main()
