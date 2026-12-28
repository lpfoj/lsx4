"""Execute production Gen5 secondary-export annotations, admission and capability gates."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
GEN5 = ROOT / 'third_party/gen5_shader_translator/src/graphics/shader'


class Ps5DualSource(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_actual_annotations_preserve_ordinary_mrt_and_vertex_interfaces(self):
        text = (GEN5 / 'recompiler/spirvEmitter/spirvEmitterModule.cpp').read_text(encoding='utf-8')
        function = execution.block(text, 'void AddOutputAnnotationsAndNames(')
        self.execute(r'''
#include <cassert>
#include <cstdint>
#include <initializer_list>
#include <string>
#include <vector>
enum {OpMemberDecorate, OpDecorate, DecorationBuiltIn, DecorationBlock,
 DecorationLocation=30,DecorationIndex=32,BuiltInPosition=100,
 BuiltInFragDepth,BuiltInSampleMask};
enum class ShaderType {Pixel,Vertex,Compute};
namespace IR {enum class StageOutputKind{Parameter,Mrt,Depth,Position,SampleMask};}
struct Output {IR::StageOutputKind kind;uint32_t index,location,variable_id;std::string debug_name;};
struct Builder {std::vector<std::vector<uint32_t>> annotations;
 void AddName(uint32_t,const char*){}
 void AddAnnotation(std::initializer_list<uint32_t> x){annotations.emplace_back(x);}};
struct Pixel {bool dual_source_blending=false;};
struct EmitterState {uint32_t per_vertex_variable=0,per_vertex_type=0,depth_variable=0,sample_mask_variable=0;
 std::vector<Output> outputs;Builder builder;ShaderType stage=ShaderType::Pixel;Pixel* pixel_input_info=nullptr;};
''' + function + r'''
int main(){
 Pixel p;EmitterState s;s.pixel_input_info=&p;
 s.outputs={{IR::StageOutputKind::Mrt,0,0,7,"primary"},{IR::StageOutputKind::Mrt,1,1,8,"secondary"},
 {IR::StageOutputKind::Parameter,3,3,9,"varying"}};
 AddOutputAnnotationsAndNames(s);
 assert((s.builder.annotations==std::vector<std::vector<uint32_t>>{
 {OpDecorate,7,30,0},{OpDecorate,8,30,1},{OpDecorate,9,30,3}}));
 s.builder.annotations.clear();p.dual_source_blending=true;AddOutputAnnotationsAndNames(s);
 assert((s.builder.annotations==std::vector<std::vector<uint32_t>>{
 {OpDecorate,7,30,0},{OpDecorate,7,32,0},{OpDecorate,8,30,0},{OpDecorate,8,32,1},{OpDecorate,9,30,3}}));
 s.builder.annotations.clear();s.stage=ShaderType::Vertex;AddOutputAnnotationsAndNames(s);
 assert(s.builder.annotations.size()==3&&s.builder.annotations[1][3]==1);
 s.builder.annotations.clear();s.stage=ShaderType::Pixel;s.pixel_input_info=nullptr;AddOutputAnnotationsAndNames(s);
 assert(s.builder.annotations.size()==3&&s.builder.annotations[1][3]==1);
}
''')

    def test_actual_preflight_rejects_missing_secondary_and_extra_targets(self):
        text = (GEN5 / 'recompiler/SpirvEmitter.cpp').read_text(encoding='utf-8')
        preflight = execution.block(text, 'if (program.stage == ShaderType::Pixel && pixel_input_info != nullptr &&')
        self.execute(r'''
#include <cassert>
#include <cstdint>
#include <string>
#include <vector>
enum class ShaderType{Pixel,Vertex};
namespace IR {enum class StageOutputKind {Mrt,Depth};}
namespace IR {enum class Opcode {Export};enum class ExportTargetKind {Mrt};}
enum class ShaderAlphaBlendSource {None};
struct Output{IR::StageOutputKind kind;uint32_t index;};
struct Instruction{IR::Opcode op;struct {uint32_t en,index;IR::ExportTargetKind kind;} export_info;};
struct Block{std::vector<Instruction> instructions;};
struct Program {ShaderType stage;struct {std::vector<Output> outputs;} info;std::vector<Block> blocks;};
struct Pixel {bool dual_source_blending;ShaderAlphaBlendSource alpha_blend_source=ShaderAlphaBlendSource::None;};
void SetError(std::string* e,const char* s){*e=s;}
bool validate(const Program& program,const Pixel* pixel_input_info,std::string* error){
''' + preflight + r'''
 return true;}
int main(){std::string e;Pixel p{true};
 for(unsigned mask=0;mask<256;++mask){Program a{ShaderType::Pixel,{}};
  for(unsigned i=0;i<8;++i)if(mask&(1u<<i))a.info.outputs.push_back({IR::StageOutputKind::Mrt,i});
  a.info.outputs.push_back({IR::StageOutputKind::Depth,0});
  assert(validate(a,&p,&e)==(mask==3));
  p.dual_source_blending=false;assert(validate(a,&p,&e));p.dual_source_blending=true;
  a.stage=ShaderType::Vertex;assert(validate(a,&p,&e));
 }
 Program a{ShaderType::Pixel,{}};assert(validate(a,nullptr,&e));
}
''')

    def test_supported_enabled_limit_gate_independent_of_driver_family(self):
        profile = (ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_capability_profile.h').read_text(encoding='utf-8')
        function = execution.block(profile, 'constexpr bool DualSourceBlendingAvailable(')
        self.execute('#include <cassert>\n#include <cstdint>\nusing u32=uint32_t;\n' + function + r'''
int main(){
 // Identical decisions for legacy Mali and current Adreno; API/version is not a feature.
 for(unsigned family=0;family<2;++family)for(unsigned supported=0;supported<2;++supported)
 for(unsigned enabled=0;enabled<2;++enabled)for(unsigned limit=0;limit<4;++limit)
 assert(DualSourceBlendingAvailable(supported,enabled,limit)==bool(supported&&enabled&&limit>=1));
}
''')

    def test_production_cache_export_mapping_feature_and_draw_handshake(self):
        runtime = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        probe = execution.block(runtime, 'const auto probe_graphics_stage =')
        key = probe[:probe.index('graphics_probe_cache.Find(cache_key)')]
        self.assertIn('AgcCbBlend0Control', key)
        self.assertIn('request.pixel_dual_source_blending = pixel_blend.dual_source', probe)
        for field in ('pixel_target_output_mode', 'pixel_target_export_mapping'):
            self.assertRegex(probe, rf'request\.{field}\[1\] =\s*request\.{field}\[0\]')
        wrapper = (ROOT / 'src/executor/ps5_desktop/gen5_compute_recompiler.cpp').read_text(encoding='utf-8')
        self.assertIn('program_info->dual_source_blending =', wrapper)
        presenter = (ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text(encoding='utf-8')
        self.assertIn('enabled_features.dualSrcBlend = supported_features.dualSrcBlend', presenter)
        self.assertIn('Vulkan::DualSourceBlendingAvailable(', presenter)
        draw = execution.block(presenter, 'bool ExecuteVulkanGen5Graphics(')
        self.assertIn('pixel_program.dual_source_blending != blend_contract.dual_source', draw)
        self.assertIn('pixel_program.mrt_output_mask != 3u', draw)
        self.assertLess(draw.index('blend-dual-source-unavailable'), draw.index('using NativeBuffer=Gen5ReusableHostBuffer;'))
        self.assertIn('!presenter.dual_source_blending_supported', draw)


if __name__ == '__main__':
    unittest.main()
