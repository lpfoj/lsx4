"""Actual dispatch selector: immutable original, PS5 opt-in, refusal fallback."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class ComputeSpirvCandidate(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_selector_ownership_and_fallback(self):
        header=(ROOT/'src/executor/ps5_desktop/gen5_compute_spirv_candidate.h').read_text()
        header=header.replace('"executor/ps5_desktop/gen5_spirv_optimizer.h"',
            '"'+(ROOT/'src/executor/ps5_desktop/gen5_spirv_optimizer.h').as_posix()+'"')
        self.execute(header+r'''
#include <cassert>
namespace Lsx4::Ps5Desktop {
int attempts{};
bool refuse{};
bool OptimizeGen5ComputeSpirvCandidate(std::span<const uint32_t> in,
 std::vector<uint32_t>& out,std::string& error) {
 ++attempts; out.assign(in.begin(),in.end());
 if(refuse){out.push_back(99);error="refused";return false;}
 out.back()=42; return true;
}
}
int main() {
 using namespace Lsx4::Ps5Desktop;
 std::vector<uint32_t> original{1,2,3}, stored{77};
 std::span<const uint32_t> selected;
 std::string error="old";
 for(auto flags: {std::pair{false,false},std::pair{false,true},std::pair{true,false}}) {
  assert(!SelectGen5ComputeSpirvCandidate(flags.first,flags.second,original,stored,selected,error));
  assert(selected.data()==original.data()&&stored.empty()&&error.empty()&&attempts==0);
 }
 assert(SelectGen5ComputeSpirvCandidate(true,true,original,stored,selected,error));
 assert(selected.data()==stored.data()&&selected.back()==42&&original.back()==3);
 refuse=true;
 assert(!SelectGen5ComputeSpirvCandidate(true,true,original,stored,selected,error));
 assert(selected.data()==original.data()&&stored.empty()&&error=="refused"&&original.back()==3);
}
''')

    def test_native_image_dispatch_keys_the_selected_words(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        body=execution.block(text,'bool ExecuteVulkanGen5ComputeImages(')
        self.assertIn('native_ps5_layout, presenter.compute_spirv_optimizer_diagnostic',body)
        self.assertIn('presenter, effective_compute_spirv,',body)
        buffers=execution.block(text,'bool ExecuteVulkanGen5ComputeBuffers(')
        self.assertNotIn('SelectGen5ComputeSpirvCandidate',buffers)
        optimizer=(ROOT/'src/executor/ps5_desktop/gen5_spirv_optimizer.cpp').read_text()
        self.assertIn('spvOptimizerOptionsSetRunValidator(options,true)',optimizer)
        self.assertIn('spvOptimizerOptionsSetPreserveBindings(options,true)',optimizer)
        self.assertIn('spvOptimizerOptionsSetPreserveSpecConstants(options,true)',optimizer)
        self.assertIn('validator.Validate(candidate)',optimizer)
        self.assertIn('original.size()>word_limit',optimizer)
        self.assertIn('candidate.size()>word_limit',optimizer)
        self.assertIn('entry.optimized.size() > word_limit',optimizer)
        self.assertIn('output, error, 262144u',optimizer)
        self.assertIn('output, error, 524288u',optimizer)

    def test_actual_budgets_and_shared_cache_do_not_widen_graphics(self):
        text=(ROOT/'src/executor/ps5_desktop/gen5_spirv_optimizer.cpp').read_text()
        functions='\n'.join(execution.block(text,signature) for signature in (
            'static bool OptimizeGen5SpirvCandidateBounded(',
            'bool OptimizeGen5SpirvCandidate(', 'bool OptimizeGen5ComputeSpirvCandidate('))


        self.execute(r'''
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <mutex>
#include <span>
#include <string>
#include <vector>
#define LSX4_PS5_SPIRV_OPTIMIZER 1
enum {SPV_ENV_VULKAN_1_1};
using spv_message_level_t=int;struct spv_position_t{};
bool opts[3]{};int runs=0;size_t expanded=300000;bool valid=true;
int* spvOptimizerOptionsCreate(){return new int;}
void spvOptimizerOptionsDestroy(int*p){delete p;}
void spvOptimizerOptionsSetRunValidator(int*,bool v){opts[0]=v;}
void spvOptimizerOptionsSetPreserveBindings(int*,bool v){opts[1]=v;}
void spvOptimizerOptionsSetPreserveSpecConstants(int*,bool v){opts[2]=v;}
namespace spvtools {
struct Optimizer {
 explicit Optimizer(int){}template<class T>void SetMessageConsumer(T){}
 void RegisterPerformancePasses(){}
 bool Run(const uint32_t*p,size_t n,std::vector<uint32_t>*out,int*){
  assert(opts[0]&&opts[1]&&opts[2]);++runs;out->assign(p,p+n);out->resize(expanded);return true;
 }
};
struct SpirvTools {explicit SpirvTools(int){}bool Validate(const std::vector<uint32_t>&){return valid;}};
}
''' + functions + r'''
int main(){
 std::vector<uint32_t> input(210000),out;input[0]=0x07230203u;input[1]=0x00010300u;
 std::string error;
 assert(OptimizeGen5ComputeSpirvCandidate(input,out,error)&&out.size()==300000&&runs==1);
 assert(!OptimizeGen5SpirvCandidate(input,out,error)&&out.empty());
 assert(error=="optimizer-cached-output-contract"&&runs==1);
 input.resize(304313);expanded=304313;
 assert(!OptimizeGen5SpirvCandidate(input,out,error)&&runs==1);
 assert(OptimizeGen5ComputeSpirvCandidate(input,out,error)&&out.size()==304313&&runs==2);
 assert(OptimizeGen5ComputeSpirvCandidate(input,out,error)&&runs==2);
 input.resize(524289);
 assert(!OptimizeGen5ComputeSpirvCandidate(input,out,error)&&out.empty()&&runs==2);
 input.resize(524288);expanded=524289;
 assert(!OptimizeGen5ComputeSpirvCandidate(input,out,error)&&out.empty()&&runs==3);
 expanded=524288;valid=false;
 assert(!OptimizeGen5ComputeSpirvCandidate(input,out,error)&&out.empty()&&runs==4);
 assert(error=="optimizer-output-validation");
 valid=true;
 assert(OptimizeGen5ComputeSpirvCandidate(input,out,error)&&out.size()==524288&&runs==5);
 input[0]=0;assert(!OptimizeGen5ComputeSpirvCandidate(input,out,error)&&out.empty()&&runs==5);
}
''')


if __name__=='__main__': unittest.main()
