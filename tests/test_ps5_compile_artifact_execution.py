"""Cold shader optimization, exact policy identity and hot binding freshness."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
from tests import test_ps5_shader_program_borrow_execution as borrow

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'src/executor/ps5_desktop/gen5_compute_recompiler.cpp'


class CompileArtifact(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_real_cache_cold_once_500_fresh_bindings_and_refused_original(self):
        fixture = borrow.ShaderProgramBorrow().cache_fixture()
        policy = ROOT/'src/executor/ps5_desktop/gen5_compile_artifact_optimization.h'
        cold = execution.block(SOURCE.read_text(), '    if (!reused_compilation) {\n        const auto original_words')
        footprint = ROOT/'src/executor/ps5_desktop/gen5_shader_code_footprint.h'
        self.execute(fixture+'\n#include "'+policy.as_posix()+'"\n#include "'+footprint.as_posix()+'"\n'+r'''
// This fixture exercises the cold optimizer with the vertex policy OFF. A
// production-decoder certificate has its separate execution/contract suite.
namespace Libs::Graphics::ShaderRecompiler::Decoder {
enum class Opcode {SSetpcB64,SBranch,SCbranchExecnz,SEndpgm};
struct Instruction {unsigned pc{},word_count{},branch_target{};Opcode opcode{};};
struct Program {std::vector<Instruction> instructions;};
bool DecodeProgram(std::span<const uint32_t>,Program&,std::string*){assert(false);return false;}
}
namespace ShaderRecompiler=Libs::Graphics::ShaderRecompiler;
namespace Lsx4::Ps5Desktop {
unsigned opt_calls{},compute_calls{};bool succeed=true;
bool OptimizeGen5SpirvCandidate(std::span<const uint32_t> in,std::vector<uint32_t>&out,std::string&){
 ++opt_calls;out.assign(in.begin(),in.end());out.push_back(999);return succeed;
}
bool OptimizeGen5ComputeSpirvCandidate(std::span<const uint32_t> in,std::vector<uint32_t>&out,std::string&e){
 ++compute_calls;return OptimizeGen5SpirvCandidate(in,out,e);
}
}
int main(){
 Fixture f;auto& gen5_shader_reuse=f.cache;
 auto request=f.request;request.stage=Gen5ShaderStage::Compute;
 auto call=[&](bool enabled,bool expect_optimized){
  request.optimize_spirv=enabled;
  Result result;unsigned compute_lds_bytes=1024;bool optimized_spirv=false;
  Gen5ShaderReuseCache::BorrowedProgram borrowed;
  const bool reused_compilation=gen5_shader_reuse.Find(request,result,compute_lds_bytes,borrowed,&optimized_spirv);
  if(!reused_compilation)result=f.original;
''' + cold + r'''
  assert(optimized_spirv==expect_optimized);
  assert(result.spirv.size()==(expect_optimized?4u:3u));
  if(reused_compilation){assert(result.resources.word==f.memory.word);
   assert(result.resources.dynamic==request.user_data[0]);}
 };
 call(false,false);assert(opt_calls==0);
 call(true,true);assert(opt_calls==1&&compute_calls==1);
 for(unsigned i=0;i<500;++i){request.user_data[0]=i;f.memory.word=0x90000|i;call(true,true);}
 assert(opt_calls==1&&f.memory.reads>=500);
 call(false,false);assert(opt_calls==1); // unoptimized entry never aliased
 request.stage=Gen5ShaderStage::Pixel;call(true,false);assert(opt_calls==1&&compute_calls==1);
 request.stage=Gen5ShaderStage::Compute;
 // Changed static policy/code must compile; a refused optimization keeps ALL original words.
 succeed=false;++request.wave_size;call(true,false);assert(opt_calls==2);
 call(true,false);assert(opt_calls==2); // fallback is cached too, not retried every draw
 request.disable_shader_reuse=true;call(true,false);assert(opt_calls==3);
}
''')

    def test_helper_failure_disabled_and_compute_selection(self):
        policy = ROOT/'src/executor/ps5_desktop/gen5_compile_artifact_optimization.h'
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+policy.as_posix()+'"\n'+r'''
#include <cassert>
namespace Lsx4::Ps5Desktop {
unsigned graphics{},compute{};bool success=false;
bool OptimizeGen5SpirvCandidate(std::span<const uint32_t>,std::vector<uint32_t>&out,std::string&){
 ++graphics;out={666};return success;
}
bool OptimizeGen5ComputeSpirvCandidate(std::span<const uint32_t>,std::vector<uint32_t>&out,std::string&){
 ++compute;out={777};return success;
}
}
using namespace Lsx4::Ps5Desktop;
int main(){Gen5ComputeCompileRequest r;std::vector<uint32_t>code{1,2,3};const auto saved=code;
 assert(!OptimizeGen5CompileArtifact(r,code)&&code==saved&&compute==0&&graphics==0);
 r.optimize_spirv=true;r.stage=Gen5ShaderStage::Pixel;
 assert(!OptimizeGen5CompileArtifact(r,code)&&code==saved&&graphics==0);
 r.stage=Gen5ShaderStage::Compute;
 assert(!OptimizeGen5CompileArtifact(r,code)&&code==saved&&compute==1);
 success=true;assert(OptimizeGen5CompileArtifact(r,code)&&code==std::vector<uint32_t>{777});
 r.stage=Gen5ShaderStage::Vertex;
 const auto compute_saved=code;
 assert(!OptimizeGen5CompileArtifact(r,code)&&code==compute_saved);
 bool applied=true;std::vector<uint32_t>owned;
 auto selected=SelectGen5FinalGraphicsArtifact(false,saved,owned,applied);
 assert(!applied&&selected.data()==saved.data()&&owned.empty());
 selected=SelectGen5FinalGraphicsArtifact(true,saved,owned,applied);
 assert(applied&&selected.data()==owned.data()&&owned==std::vector<uint32_t>{666});
 success=false;selected=SelectGen5FinalGraphicsArtifact(true,saved,owned,applied);
 assert(!applied&&selected.data()==saved.data()&&owned.empty());
}
''')

    def test_normalization_before_cache_insert_and_strict_title_selector(self):
        source=SOURCE.read_text()
        function=execution.block(source,'bool TryCompileGen5Compute(')
        self.assertLess(function.index('NormalizeGen5SharedLoopContinues('),
                        function.index('OptimizeGen5CompileArtifact('))
        cold=execution.block(function,'    if (!reused_compilation) {\n        const auto original_words')
        self.assertLess(cold.index('OptimizeGen5CompileArtifact('),cold.index('gen5_shader_reuse.Insert('))
        self.assertEqual(function.count('OptimizeGen5CompileArtifact('),1)
        runtime=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        self.assertEqual(runtime.count('"diag-ps5-shader-compile-opt-scoped"'),1)
        for part in runtime.split('"diag-ps5-shader-compile-opt-scoped"')[:-1]:
            self.assertIn('Ps5TitleScopedDiagnosticEnabled(',part[-200:])
        scoped=execution.block(runtime,'bool Ps5TitleScopedDiagnosticEnabled(')
        self.assertIn('!Ps5MarkerAppliesToTitle(marker.c_str(), {})',scoped)
        self.assertIn('Ps5MarkerAppliesToTitle(marker.c_str(), g_ps5_marker_title)',scoped)
        presenter=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        body=execution.block(presenter,'bool ExecuteVulkanGen5Graphics(')
        module=execution.block(body,'    const auto create_module =')
        self.assertNotIn('SelectGen5FinalGraphicsArtifact',module)
        self.assertLess(body.index('LowerGen5PositionRect('),body.index('RequestGen5FinalGraphicsArtifacts('))
        self.assertLess(body.index('ZeroGen5UnwrittenFragmentInputs('),body.index('RequestGen5FinalGraphicsArtifacts('))
        miss=execution.block(body,'        } else {\n            const bool optimized_ready')
        self.assertIn('bundle_key_ready && final_artifacts.Ready()',miss)
        self.assertIn('final_artifacts.Code(0, effective_vertex_spirv)',miss)
        self.assertIn('final_artifacts.Code(1, effective_pixel_spirv)',miss)


        self.assertIn('presenter.final_graphics_artifact_optimization};',body)
        self.assertIn('bundle_key_input.optimized_artifacts = final_artifacts.Ready();',body)
        self.assertIn('MakeGen5GraphicsPipelineKey(bundle_key_input, bundle_key)',body)
        self.assertLess(body.index('bundle_key_input.optimized_artifacts = final_artifacts.Ready();'),
                        body.index('MakeGen5GraphicsPipelineKey(bundle_key_input, bundle_key)'))


if __name__=='__main__':unittest.main()
