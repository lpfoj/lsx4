"""Official SPIR-V oracle for the production shared-continue edge split."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
TOOLS = Path(r'C:\Users\Litesav\AppData\Local\Android\Sdk\ndk\29.0.14206865\shader-tools\windows-x86_64')


class SpirvLoopContract(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_expanded_continue_exact_phi_and_rejected_nonlocal_edges(self):
        header = (ROOT/'src/executor/ps5_desktop/gen5_spirv_loop_contract.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 std::vector<uint32_t> raw={0x07230203,0x10300,0,30,0,
  (2u<<16)|248u,1,(2u<<16)|249u,2,
  (2u<<16)|248u,2,(7u<<16)|245u,10,11,12,1,13,9,
  (4u<<16)|246u,6,5,0,(4u<<16)|250u,12,3,6,
  (2u<<16)|248u,3,(3u<<16)|247u,5,0,(2u<<16)|249u,5,
  (2u<<16)|248u,5,(3u<<16)|247u,9,0,(4u<<16)|250u,12,7,8,
  (2u<<16)|248u,7,(2u<<16)|249u,9,
  (2u<<16)|248u,8,(2u<<16)|249u,9,
  (2u<<16)|248u,9,(2u<<16)|249u,2,
  (2u<<16)|248u,6,(1u<<16)|253u,(1u<<16)|56u};
 std::string error;auto good=raw;
 assert(NormalizeGen5SharedLoopContinues(good,error));
 assert(good[3]==31&&good.size()==raw.size()+4&&good[17]==30&&good[20]==30);
 auto once=good;assert(NormalizeGen5SharedLoopContinues(good,error)&&good==once);
 auto change=[&](unsigned block,unsigned target){auto bad=raw;unsigned current=0;
  for(size_t at=5;at<bad.size();at+=bad[at]>>16){
   if((bad[at]&65535)==248)current=bad[at+1];
   if(current==block&&bad[at]==((2u<<16)|249u))bad[at+1]=target;
  }return bad;};
 for(auto bad:{change(1,7),change(7,2),change(9,5),change(8,6)}){
  auto before=bad;assert(!NormalizeGen5SharedLoopContinues(bad,error)&&bad==before);
 }
}
''')

    def test_transactional_failure_noop_and_exact_phi_parent(self):
        header = (ROOT / 'src/executor/ps5_desktop/gen5_spirv_loop_contract.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 std::string error;
 std::vector<uint32_t> module={0x07230203,0x10300,0,20,0,
  (2u<<16)|248u,1, (2u<<16)|249u,2,
  (2u<<16)|248u,2, (7u<<16)|245u,10,11,12,1,13,5,
  (4u<<16)|246u,6,5,0, (4u<<16)|250u,12,3,6,
  (2u<<16)|248u,3, (3u<<16)|247u,5,0, (2u<<16)|249u,5,
  (2u<<16)|248u,5, (2u<<16)|249u,2,
  (2u<<16)|248u,6, (1u<<16)|253u, (1u<<16)|56u};
 auto original=module;
 assert(NormalizeGen5SharedLoopContinues(module,error));
 assert(module[3]==21&&module.size()==original.size()+4);
 // Values stay unchanged; only the header phi's latch predecessor moves.
 assert(module[16]==13&&module[17]==20);
 assert(module[20]==20);
 auto normalized=module;
 assert(NormalizeGen5SharedLoopContinues(module,error)&&module==normalized);
 // Invalid extent/conditional latch/ID overflow cannot publish partial edits.
 auto broken=original;broken.back()=0;auto before=broken;
 assert(!NormalizeGen5SharedLoopContinues(broken,error)&&broken==before);
 broken=original;broken[3]=UINT32_MAX;before=broken;
 assert(!NormalizeGen5SharedLoopContinues(broken,error)&&broken==before);
 broken=original;
 for(size_t i=5;i<broken.size();i+=broken[i]>>16)
  if(broken[i]==((2u<<16)|249u)&&broken[i+1]==2)broken[i+1]=6;
 before=broken;assert(!NormalizeGen5SharedLoopContinues(broken,error)&&broken==before);
}
''')

    def test_official_validator_reproduces_and_accepts_real_rewrite(self):
        assembler = TOOLS / 'spirv-as.exe'
        validator = TOOLS / 'spirv-val.exe'
        if not assembler.exists() or not validator.exists():
            self.skipTest('Official SPIR-V Tools unavailable')
        assembly = '''OpCapability Shader
OpMemoryModel Logical GLSL450
OpEntryPoint GLCompute %main "main"
OpExecutionMode %main LocalSize 1 1 1
%void = OpTypeVoid
%fn = OpTypeFunction %void
%uint = OpTypeInt 32 0
%bool = OpTypeBool
%zero = OpConstant %uint 0
%one = OpConstant %uint 1
%three = OpConstant %uint 3
%true = OpConstantTrue %bool
%main = OpFunction %void None %fn
%entry = OpLabel
OpBranch %header
%header = OpLabel
%index = OpPhi %uint %zero %entry %next %latch
%less = OpULessThan %bool %index %three
OpLoopMerge %done %latch None
OpBranchConditional %less %body %done
%body = OpLabel
OpSelectionMerge %latch None
OpBranchConditional %true %left %right
%left = OpLabel
OpBranch %latch
%right = OpLabel
OpBranch %latch
%latch = OpLabel
%step = OpPhi %uint %one %left %one %right
%next = OpIAdd %uint %index %step
OpBranch %header
%done = OpLabel
OpReturn
OpFunctionEnd
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-loop-oracle-') as directory:
            directory = Path(directory)
            source, original, output = directory/'input.spvasm', directory/'input.spv', directory/'output.spv'
            source.write_text(assembly, encoding='utf-8')
            subprocess.run([str(assembler), '--target-env', 'vulkan1.1', str(source), '-o', str(original)], check=True, capture_output=True)
            bad = subprocess.run([str(validator), '--target-env', 'vulkan1.1', str(original)], capture_output=True, text=True)
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn('merge block', bad.stderr)
            captured = Path(r'F:\lsx4-astro-diagnostics-20261010\astro-sgpr-b34a-saved-shaders\ps-500635400.spv')
            cases = [(original, output)]
            if captured.exists():
                cases.append((captured, directory/'actual-astro-normalized.spv'))
            expanded = Path(r'F:\lsx4-astro-diagnostics-20261010\astro-rejected-loop-088b')
            for raw in sorted(expanded.glob('rejected-loop-*.spv')):
                cases.append((raw, directory/('normalized-'+raw.name)))
            header = (ROOT/'src/executor/ps5_desktop/gen5_spirv_loop_contract.h').as_posix()
            code = '#include "'+header+'"\n'+r'''
#include <cassert>
#include <fstream>
#include <iterator>
using namespace Lsx4::Ps5Desktop;
void normalize(const char* from,const char* to) {
 std::ifstream in(from,std::ios::binary|std::ios::ate);auto size=in.tellg();
 assert(size>0&&size%4==0);in.seekg(0);
 std::vector<uint32_t> words(size/4);in.read((char*)words.data(),size);
 std::string error;assert(NormalizeGen5SharedLoopContinues(words,error));
 std::ofstream out(to,std::ios::binary);out.write((char*)words.data(),words.size()*4);
}
int main(){
'''
            for before, after in cases:
                code += f'normalize("{before.as_posix()}","{after.as_posix()}");\n'
            self.execute(code+'}\n')
            for _, after in cases:
                result = subprocess.run([str(validator), '--target-env', 'vulkan1.1', str(after)], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, after.name+': '+result.stderr)
            source = (ROOT/'src/executor/ps5_desktop/gen5_compute_recompiler.cpp').read_text(encoding='utf-8')
            self.assertLess(source.index('NormalizeGen5SharedLoopContinues(result.spirv'), source.index('spirv = std::move(result.spirv)'))


if __name__ == '__main__':
    unittest.main()
