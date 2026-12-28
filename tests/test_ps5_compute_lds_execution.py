"""Execute the LDS extent adapter and validate its output with official SPIR-V Tools."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
TOOLS = Path(r'C:\Users\Litesav\AppData\Local\Android\Sdk\ndk\29.0.14206865\shader-tools\windows-x86_64')
HEADER = (ROOT/'src/executor/ps5_desktop/gen5_compute_lds.h').as_posix()

ASSEMBLY = '''OpCapability Shader
OpMemoryModel Logical GLSL450
OpEntryPoint GLCompute %main "main"
OpExecutionMode %main LocalSize 1 1 1
%void = OpTypeVoid
%fn = OpTypeFunction %void
%uint = OpTypeInt 32 0
%bool = OpTypeBool
%extent = OpConstant %uint 1024
%address = OpConstant %uint 6000
%two = OpConstant %uint 2
%one = OpConstant %uint 1
%array = OpTypeArray %uint %extent
%ptr_array = OpTypePointer Workgroup %array
%ptr_word = OpTypePointer Workgroup %uint
%lds = OpVariable %ptr_array Workgroup
%main = OpFunction %void None %fn
%entry = OpLabel
%index = OpShiftRightLogical %uint %address %two
%in_bounds = OpULessThan %bool %index %extent
%unrelated = OpIAdd %uint %extent %one
OpSelectionMerge %end None
OpBranchConditional %in_bounds %body %end
%body = OpLabel
%pointer = OpAccessChain %ptr_word %lds %index
OpStore %pointer %one
OpBranch %end
%end = OpLabel
OpReturn
OpFunctionEnd
'''


class ComputeLds(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_declaration_units_and_no_truncated_device_route(self):
        self.execute('#include "'+HEADER+'"\n#include <cassert>\nusing namespace Lsx4::Ps5Desktop;\n'+r'''
int main(){
 assert(Gen5DeclaredComputeLdsDwords(96u<<15)==12288u);
 assert(Gen5DeclaredComputeLdsDwords((96u<<15)|0x40000440u)==12288u);
 assert(Gen5DeclaredComputeLdsDwords(0)==0);
 assert(Gen5DeclaredComputeLdsDwords(0x1ffu<<15)==65408u);
 assert(Gen5ComputeLdsFitsDevice(49152,65536));
 assert(!Gen5ComputeLdsFitsDevice(49152,32768));
 assert(Gen5ComputeLdsFitsDevice(4096,16384));
 assert(!Gen5ComputeLdsFitsDevice(65540,131072));
 std::vector<uint32_t> bad={0x07230203,0x10300,0,32,0,0};
 auto original=bad;uint32_t allocated=999;std::string error;
 assert(!ConfigureGen5ComputeLds(bad,12288,allocated,error));
 assert(allocated==0 && bad==original);
}
''')

    def test_official_module_bounds_preservation_and_transactional_rejection(self):
        assembler, validator = TOOLS/'spirv-as.exe', TOOLS/'spirv-val.exe'
        if not assembler.exists() or not validator.exists():
            self.skipTest('Official SPIR-V Tools unavailable')
        with tempfile.TemporaryDirectory(prefix='lsx4-compute-lds-') as name:
            directory = Path(name)
            asm, raw, output = directory/'test.spvasm', directory/'input.spv', directory/'output.spv'
            asm.write_text(ASSEMBLY)
            subprocess.run([str(assembler),'--target-env','vulkan1.1',str(asm),'-o',str(raw)],check=True,capture_output=True)
            subprocess.run([str(validator),'--target-env','vulkan1.1',str(raw)],check=True,capture_output=True)
            self.execute('#include "'+HEADER+'"\n#include <cassert>\n#include <fstream>\n'
                'using namespace Lsx4::Ps5Desktop;\nint main(){\n'
                f'std::ifstream f("{raw.as_posix()}",std::ios::binary|std::ios::ate);'
                r'''
 auto bytes=f.tellg();assert(bytes>0&&bytes%4==0);f.seekg(0);
 std::vector<uint32_t> original(bytes/4);f.read((char*)original.data(),bytes);
 uint32_t size{};std::string error;
 for(auto extent:{0u,128u,1024u}){
  auto same=original;assert(ConfigureGen5ComputeLds(same,extent,size,error));
  assert(same==original&&size==4096);
 }
 auto module=original;
 assert(ConfigureGen5ComputeLds(module,12288,size,error));assert(size==49152);
 assert(module.size()==original.size()+12&&module[3]==original[3]+3);
 const auto fresh=original[3];bool bound=false,unrelated=false,oldConstant=false,newConstant=false;
 for(size_t p=5;p<module.size();p+=module[p]>>16){
  auto op=module[p]&65535;
  if(op==176){bound=true;assert(module[p+4]==fresh);}
  if(op==128){unrelated=true;assert(module[p+3]!=fresh);}
  if(op==43&&module[p+3]==1024)oldConstant=true;
  if(op==43&&module[p+3]==12288){newConstant=true;assert(module[p+2]==fresh);}
 }
 assert(bound&&unrelated&&oldConstant&&newConstant);
 auto once=module;assert(ConfigureGen5ComputeLds(module,12288,size,error)&&module==once);
 for(auto request:{16385u,65408u,UINT32_MAX}){
  auto bad=original;assert(!ConfigureGen5ComputeLds(bad,request,size,error)&&bad==original&&size==0);
 }
 // An index used outside its DS address/guard is not safely identifiable.
 auto bad=original;uint32_t index{};
 for(size_t p=5;p<bad.size();p+=bad[p]>>16)
  if((bad[p]&65535)==176)index=bad[p+3];
 for(size_t p=5;p<bad.size();p+=bad[p]>>16)
  if((bad[p]&65535)==128)bad[p+3]=index;
 auto before=bad;assert(!ConfigureGen5ComputeLds(bad,12288,size,error)&&bad==before);
 // Truncation or a second workgroup backing also cannot partially modify input.
 bad=original;bad.pop_back();before=bad;
 // Missing FunctionEnd is left to the official validator, so use a malformed word extent.
 bad[5]=0;before=bad;assert(!ConfigureGen5ComputeLds(bad,12288,size,error)&&bad==before);
'''+f'std::ofstream out("{output.as_posix()}",std::ios::binary);'
                'out.write((char*)module.data(),module.size()*4);}\n')
            result = subprocess.run([str(validator),'--target-env','vulkan1.1',str(output)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_request_and_both_compute_routes_keep_hardware_limit(self):
        runtime = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        compiler = (ROOT/'src/executor/ps5_desktop/gen5_compute_recompiler.cpp').read_text()
        renderer = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        self.assertIn('Gen5DeclaredComputeLdsDwords(compute_rsrc2)', runtime)
        self.assertIn('value(AgcComputePgmRsrc2),', runtime)
        self.assertIn('request.stage == Gen5ShaderStage::Compute &&\n        !ConfigureGen5ComputeLds', compiler)
        for signature in ('bool ExecuteVulkanGen5ComputeBuffers(', 'bool ExecuteVulkanGen5ComputeImages('):
            route = execution.block(renderer,signature)
            self.assertLess(route.index('Gen5ComputeLdsFitsDevice('),route.index('struct '))
            self.assertIn('physical_properties.limits.maxComputeSharedMemorySize',route)
            self.assertIn('(not truncated)',route)


if __name__ == '__main__':
    unittest.main()
