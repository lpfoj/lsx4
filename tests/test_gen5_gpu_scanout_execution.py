"""Exact VideoOut shader addressing/conversion, limits, retirement and fallback."""
from pathlib import Path
import re
import unittest
import test_exact_snapshot_retry_execution as execution
ROOT=Path(__file__).resolve().parents[1]

class GpuScanout(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_shader_integer_contract_against_every_cpu_texel(self):
        shader=(ROOT/'src/executor/ps5_desktop/gen5_gpu_scanout.comp').read_text()


        body=execution.block(shader,'void main()').replace('void main()','void shade()')
        body=body.replace('gl_GlobalInvocationID.x','test_x').replace('gl_WorkGroupID.y','test_y')
        self.execute('#include "'+(ROOT/'src/executor/ps5_desktop/gen5_gpu_scanout_plan.h').as_posix()+'"\n'+r'''
#include <cassert>
#include <vector>
#include <utility>
using namespace Lsx4::Ps5Desktop;using uint=std::uint32_t;
struct Params {uint width,height,macro_columns,table_word,format;}p;
struct Buffer {std::vector<uint> words;}src,dst;
uint test_x,test_y;
''' +body+r'''
int main(){
 for(std::uint64_t format:{0x8000000022000000ull,0x8000000000000000ull,
                          0x8100000022000000ull,0x8100000000000000ull})
 for(auto shape:{std::pair{1u,1u},std::pair{127u,129u},std::pair{129u,127u},
                std::pair{1920u,1080u},std::pair{3840u,2160u}}){
   auto [w,h]=shape;const auto plan=MakeGen5GpuScanoutPlan(w,h,format);assert(plan.valid);
   p={plan.push[0],plan.push[1],plan.push[2],plan.push[3],plan.push[4]};
   src.words.resize(plan.input_bytes/4);dst.words.assign(plan.output_bytes/4,0xdeadbeef);
   for(size_t i=0;i<plan.source_bytes/4;++i)src.words[i]=uint(i*2654435761u+17u);
   std::memcpy(src.words.data()+plan.source_bytes/4,plan.axes.data(),sizeof(plan.axes));
   std::vector<std::uint8_t> oracle(plan.output_bytes);
   assert(DecodeAgcVideoOut32Rgba({reinterpret_cast<const std::uint8_t*>(src.words.data()),
       plan.source_bytes},oracle,w,h,format));
   for(test_y=0;test_y<h;++test_y)for(test_x=0;test_x<plan.groups[0]*128u;++test_x){
       if(test_x<w){
         const auto address=((test_y>>7)*p.macro_columns+(test_x>>7))*65536ull+
           (src.words[p.table_word+(test_x&127)]^src.words[p.table_word+128+(test_y&127)]);
         assert(address==AgcVideoOut32ByteOffset(w,test_x,test_y));
         assert(address+4<=plan.source_bytes);
       }
       shade();
   }
   assert(std::memcmp(oracle.data(),dst.words.data(),oracle.size())==0);
 }
 // Exercise every 10-bit rounding value and every 2-bit alpha in both orders.
 for(uint order:{0u,1u})for(uint alpha=0;alpha<4;++alpha)for(uint value=0;value<1024;++value){
   p={1,1,1,16384,2u|order};src.words.assign(16384+256,0);dst.words.resize(1);
   src.words[0]=value|((1023-value)<<10)|((value^511u)<<20)|(alpha<<30);
   test_x=test_y=0;shade();uint cpu{};
   assert(ConvertAgcVideoOut32Texel(src.words[0],order?0x8100000022000000ull:
       0x8100000000000000ull,cpu)&&dst.words[0]==cpu);
 }
}
''')

    def test_exact_device_admission_and_original_fallback_contract(self):
        self.execute('#include "'+(ROOT/'src/executor/ps5_desktop/gen5_gpu_scanout_plan.h').as_posix()+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 const auto p=MakeGen5GpuScanoutPlan(3840,2160,0x8000000022000000ull);
 const std::uint32_t counts[]{65535,65535,65535};
 assert(Gen5GpuScanoutLimits(p,128u*1024u*1024u,2,20,128,128,counts));
 for(auto shape:{std::pair{0u,1u},std::pair{8193u,1u},std::pair{8192u,8192u}})
    assert(!MakeGen5GpuScanoutPlan(shape.first,shape.second,0x8000000022000000ull).valid);
 assert(!MakeGen5GpuScanoutPlan(1,1,0x8200000022000000ull).valid);
 assert(!Gen5GpuScanoutLimits(p,p.input_bytes-1,2,20,128,128,counts));
 assert(!Gen5GpuScanoutLimits(p,UINT32_MAX,1,20,128,128,counts));
 assert(!Gen5GpuScanoutLimits(p,UINT32_MAX,2,19,128,128,counts));
 assert(!Gen5GpuScanoutLimits(p,UINT32_MAX,2,20,127,128,counts));
 assert(!Gen5GpuScanoutLimits(p,UINT32_MAX,2,20,128,127,counts));
 for(unsigned axis=0;axis<3;++axis){
   std::uint32_t denied[]{p.groups[0],p.groups[1],1};--denied[axis];
   assert(!Gen5GpuScanoutLimits(p,UINT32_MAX,2,20,128,128,denied));
 }
}
''')
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        submit=execution.block(text,'bool SubmitFrame(')
        self.assertLess(submit.index('vkGetFenceStatus('),submit.index('scanout->read_bytes('))
        self.assertIn('if (fence_status == VK_NOT_READY)',submit)
        self.assertIn('scanout->plan.source_bytes)',submit)
        self.assertIn('scanout->plan.input_bytes}',submit)
        self.assertIn('scanout->plan.output_bytes}',submit)
        self.assertIn('VK_ACCESS_HOST_WRITE_BIT',submit)
        self.assertIn('VK_ACCESS_SHADER_WRITE_BIT,VK_ACCESS_TRANSFER_READ_BIT|VK_ACCESS_HOST_READ_BIT',submit)
        self.assertLess(submit.index('WaitForSubmittedFenceAndRetire('),submit.index('std::memcmp(oracle.data()'))
        self.assertLess(submit.index('if(!exact)return false;'),submit.index('vkQueuePresentKHR('))
        ensure=execution.block(text,'bool EnsureGpuScanoutBuffers(')
        self.assertLess(ensure.index('if(presenter.submission_in_flight)return false;'),
                        ensure.index('DestroyGpuScanoutBuffers('))
        self.assertIn('if(fallback!=std::numeric_limits<std::uint32_t>::max()&&fallback!=type)',ensure)
        api=execution.block(text,'bool PresentVulkanNativeScanout(')
        self.assertIn('g_presenter.render_capture',api)
        self.assertLess(api.index('Gen5GpuScanoutLimits('),api.index('gpu_scanout_pipeline.Ensure('))
        self.assertIn('g_presenter.gpu_scanout_failed=true;return false;',api)
        runtime=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        present=execution.block(runtime,'void PresentGuestTextureToAndroid(')
        self.assertIn('!native_splash_active&&!has_gpu_frame&&!has_cpu_frame',present)
        self.assertIn('return TryReadGuestBytes(address,bytes,size);',present)


        cpu_fallback=present.index('TryReadGuestPresenterRgba(',present.index('const std::uint8_t* rgba{};'))
        self.assertLess(present.index('PresentVulkanNativeScanout('),cpu_fallback)
        words=re.findall(r'0x([\da-f]{8})u',(ROOT/'src/executor/ps5_desktop/gen5_gpu_scanout_spirv.inc').read_text())
        self.assertEqual(words[:2],['07230203','00010000'])

if __name__=='__main__':unittest.main()
