"""GPU addressing plan compared byte-for-byte with existing CPU swizzle code."""
from pathlib import Path
import unittest
import test_exact_snapshot_retry_execution as execution
ROOT=Path(__file__).resolve().parents[1]
class GpuDetile(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute
    def test_plan_is_exact_cpu_oracle_and_bounds(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        funcs='\n'.join(execution.block(text,n) for n in ('bool GetGen5SwizzlePattern(','bool TransformGen5GuestImage('))
        self.execute('#include "'+(ROOT/'src/executor/ps5_desktop/agc_video_scanout.h').as_posix()+'"\n'
            '#include "'+(ROOT/'src/executor/ps5_desktop/gen5_gpu_detile_plan.h').as_posix()+'"\n'
            '#include <cassert>\n#include <cstring>\n#include <vector>\n'
            'inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}\n'
            'inline int __builtin_popcount(unsigned v){return std::popcount(v);}\n'
            'using namespace Lsx4::Ps5Desktop;\n'+funcs+r'''
int main(){
 for(unsigned mode:{24u,27u}) for(unsigned b:{1u,2u,4u,8u,16u})
 for(auto shape:{std::pair{4u,1u},std::pair{16u,17u},std::pair{516u,259u},
       std::pair{1920u,1080u},std::pair{3840u,2160u},std::pair{4100u,33u}}){
  auto [w,h]=shape;auto n=16u-std::countr_zero(b);auto bw=1u<<((n+1)/2),bh=1u<<(n/2);
  unsigned depth=w==516u?16u:w==16u?192u:1u;
  const size_t ts=size_t((w+bw-1)/bw)*((h+bh-1)/bh)*65536u,ls=size_t(w)*h*b;
  const size_t tiled=ts*depth,linear=ls*depth;
  std::vector<uint8_t> src(tiled),ref(linear),actual(linear);
  unsigned seed=19;for(auto& v:src){seed=seed*1664525+1013904223;v=uint8_t(seed>>24);}
  Gen5GpuDetilePlan p;assert(MakeGen5GpuDetilePlan(mode,w,h,b,tiled,linear,p,depth));
  for(unsigned z=0;z<depth;++z)
   assert(TransformGen5GuestImage(true,std::span<const uint8_t>(src).subspan(z*ts,ts),
      std::span<uint8_t>(ref).subspan(z*ls,ls),mode,w,h,b,true,z,false,false,false));
  for(unsigned byte=0;byte<linear;byte++){
   auto source=Gen5DetileSourceByte(p,byte);assert(source<src.size());
   actual[byte]=src[source];
   if(b>=4u && byte%4u==0)assert(source%4u==0);
  }
  assert(actual==ref);
  assert(!MakeGen5GpuDetilePlan(mode,w,h,b,tiled-1,linear,p,depth));
  assert(!MakeGen5GpuDetilePlan(mode,w,h,b,tiled,linear-1,p,depth));
 }
 Gen5GpuDetilePlan p;
 assert(!MakeGen5GpuDetilePlan(0,100,100,4,65536,40000,p));
 assert(!MakeGen5GpuDetilePlan(27,13,17,2,65536,442,p));
 assert(!MakeGen5GpuDetilePlan(27,4,4,4,65536,64,p,0));
 assert(!MakeGen5GpuDetilePlan(27,4,4,4,65536,64,p,257));
 assert(!MakeGen5GpuDetilePlan(27,4,4,3,65536,64,p));
 assert(!MakeGen5GpuDetilePlan(27,4,4,4,0x20000004u,64,p));
 assert(!MakeGen5GpuDetilePlan(27,0,1,4,65536,4,p));
 assert(!MakeGen5GpuDetilePlan(27,32768,1,4,262144,131072,p));
}
''')
    def test_scope_fallback_and_retirement(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        graphics=text[text.index('bool ExecuteVulkanGen5Graphics('):]
        for expected in ('draw.native_raster_domain && presenter.gpu_detile_diagnostic',
            'presenter.queue_supports_compute && !depth_alias',
            'guest.read && !guest.written && !guest.atomic',
            'VK_ACCESS_SHADER_WRITE_BIT,VK_ACCESS_TRANSFER_READ_BIT',
            'destroy_buffer(job.source); // rejected candidate: use original CPU path',
            'gpu-detile-byte-mismatch'):
            self.assertIn(expected,graphics)
        oracle=graphics.index('if(presenter.gpu_detile_verify && !deferred_submission)')
        self.assertLess(graphics.index('SubmitCommandBuffersAndRetire('),oracle)
        self.assertLess(oracle,graphics.index('const auto write_guest_buffers'))
        self.assertIn('pool_resources_retired=!deferred_submission;',graphics[:oracle])
        self.assertNotIn('gpu_detile_jobs',text[:text.index('bool ExecuteVulkanGen5Graphics(')])

    def test_compute_admission_and_retired_full_byte_oracle(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        compute=execution.block(text,'bool ExecuteVulkanGen5ComputeImages(')
        self.assertIn('native_ps5_layout && coalesce_stages &&',compute)
        self.assertIn('presenter.compute_gpu_detile_diagnostic && presenter.queue_supports_compute',compute)
        self.assertIn('guest.read && !guest.written && !guest.atomic',compute)
        self.assertIn('!native.sampled_mip_zero.active',compute)
        self.assertIn('gpu_uploaded || UploadGen5ImageSnapshot(',compute)
        self.assertIn('destroy_buffer(job.source); // Rejected candidate keeps CPU fallback.',compute)
        self.assertLess(compute.index('snapshot.ReadAll('),compute.index('MakeGen5GpuDetilePlan('))
        self.assertLess(compute.index('std::memcpy(job.source.map,tiled.data(),tiled.size())'),
                        compute.index('vkCmdDispatch(command_buffer,gx,'))

        self.assertIn('if (native_ps5_layout)',compute)
        self.assertIn('compute_gpu_detile ? &compute_staging_initialization : nullptr',compute)
        self.assertIn('(compute_gpu_detile ? VK_BUFFER_USAGE_STORAGE_BUFFER_BIT : 0u)',compute)
        retired=compute.index('result = SubmitCommandBuffersAndRetire(')
        oracle=compute.index('if(presenter.gpu_detile_verify)')
        self.assertLess(retired,oracle)
        self.assertIn('if (result != VK_SUCCESS)',compute[retired:oracle])
        self.assertLess(oracle,compute.index('bool copied = true;'))
        self.assertIn('p.linear_bytes)==0',compute[oracle:])
        self.assertIn('presenter.compute_gpu_detile_diagnostic=false;cleanup();return false;',compute)
        self.assertIn('presenter.gpu_detile_rows_failed|=job.dispatch.rows',compute)
        for barrier in ('VK_ACCESS_HOST_WRITE_BIT,VK_ACCESS_SHADER_READ_BIT|VK_ACCESS_SHADER_WRITE_BIT',
                        'VK_ACCESS_SHADER_WRITE_BIT,VK_ACCESS_TRANSFER_READ_BIT',
                        'VK_ACCESS_SHADER_WRITE_BIT,VK_ACCESS_HOST_READ_BIT'):
            self.assertIn(barrier,compute[:retired])

        self.assertLess(compute.index('vkCmdDispatch(command_buffer,gx,'),compute.index('DriverCommandState driver_state{};'))
if __name__=='__main__':unittest.main()
