"""Reverse GPU word ownership compared with the actual CPU retile and padding."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]


class GpuRetile(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_exact_cpu_oracle_and_exclusive_dwords(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        functions='\n'.join(execution.block(source,n) for n in
            ('bool GetGen5SwizzlePattern(', 'bool TransformGen5GuestImage('))
        self.execute('#include "'+(ROOT/'src/executor/ps5_desktop/agc_video_scanout.h').as_posix()+'"\n'
            '#include "'+(ROOT/'src/executor/ps5_desktop/gen5_gpu_retile_plan.h').as_posix()+'"\n'+r'''
#include <cassert>
#include <cstring>
#include <vector>
inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}
inline int __builtin_popcount(unsigned v){return std::popcount(v);}
using namespace Lsx4::Ps5Desktop;
''' + functions+r'''
int main(){
 for(unsigned mode:{24u,27u})for(unsigned b:{4u,8u,16u})
 for(auto shape:{std::pair{17u,9u},std::pair{516u,259u},std::pair{1920u,1080u},
                 std::pair{3840u,2160u},std::pair{4100u,33u}}){
  auto [w,h]=shape;auto bits=16u-std::countr_zero(b);
  auto bw=1u<<((bits+1)/2),bh=1u<<(bits/2);
  unsigned depth=w==516u?3u:1u;
  size_t ts=size_t((w+bw-1)/bw)*((h+bh-1)/bh)*65536u,ls=size_t(w)*h*b;
  // An additional tail must remain zero exactly as on the CPU, too.
  ts+=65536u;
  std::vector<uint8_t> linear(ls*depth),ref(ts*depth),actual(ts*depth);
  std::vector<bool> occupied(ts*depth/4u);
  unsigned seed=193;for(auto& v:linear){seed=seed*1664525+1013904223;v=uint8_t(seed>>24);}
  Gen5GpuDetilePlan p;assert(MakeGen5GpuRetilePlan(mode,w,h,b,ref.size(),linear.size(),p,depth));
  assert(p.table_word==linear.size()/4u&&p.word_count==linear.size()/4u);
  for(unsigned z=0;z<depth;++z)
   assert(TransformGen5GuestImage(false,std::span<const uint8_t>(linear).subspan(z*ls,ls),
    std::span<uint8_t>(ref).subspan(z*ts,ts),mode,w,h,b,true,z,false,false,false));
  for(unsigned word=0;word<p.word_count;++word){
   const auto address=Gen5DetileSourceByte(p,word*4u);
   assert(address%4u==0&&address+4u<=actual.size()&&!occupied[address/4u]);
   occupied[address/4u]=true;
   std::memcpy(actual.data()+address,linear.data()+word*4u,4u);
  }
  assert(actual==ref); // all pixels AND all padding
 }
 Gen5GpuDetilePlan p;
 for(unsigned b:{1u,2u,3u,32u})assert(!MakeGen5GpuRetilePlan(27,128,128,b,65536,128*128*b,p));
 assert(!MakeGen5GpuRetilePlan(0,128,128,4,65536,65536,p));
 assert(!MakeGen5GpuRetilePlan(27,128,128,4,65536,65540,p));
 assert(!MakeGen5GpuRetilePlan(27,128,128,4,65535,65536,p));
 assert(!MakeGen5GpuRetilePlan(27,128,128,4,65536,65532,p));
 assert(!MakeGen5GpuRetilePlan(27,128,128,4,65536,65536,p,0));
}
''')

    def test_production_admission_order_and_fail_safe_oracle(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        body=execution.block(source,'bool ExecuteVulkanGen5ComputeImages(')
        for text in ('native_ps5_layout && coalesce_stages && presenter.gpu_retile_diagnostic',
                     'presenter.queue_supports_compute', 'maxComputeWorkGroupInvocations>=128u',
                     'maxStorageBufferRange', 'bytes>128u*1024u*1024u-compute_retile_bytes',
                     'native.sampled_mip_zero.active', 'guest.atomic',
                     'VK_ACCESS_TRANSFER_WRITE_BIT|VK_ACCESS_HOST_WRITE_BIT',
                     'VK_ACCESS_SHADER_WRITE_BIT,VK_ACCESS_HOST_READ_BIT',
                     'compute_retile_jobs.clear();', 'else presenter.gpu_retile_failed=true;'):
            self.assertIn(text,body)
        self.assertLess(body.index('snapshot.ReadAll('),body.index('MakeGen5GpuRetilePlan('))
        self.assertLess(body.index('vkCmdCopyImageToBuffer('),body.index('const VkMemoryBarrier copy_barrier'))
        retirement=body.index('result = SubmitCommandBuffersAndRetire(')
        publication=body.index('const auto retile_job=')
        self.assertLess(retirement,publication)
        self.assertIn('if (result != VK_SUCCESS)',body[retirement:publication])
        self.assertIn('std::memcmp(completed.data(),retile_job->tiled.map,native.guest_size)==0',body)
        self.assertIn('const void* publication=completed.data();',body)
        self.assertIn('completed=padding_lease.Bytes();',body)
        self.assertIn('completed=tiled;',body)
        teardown=execution.block(source,'void DestroyPresenter(')
        self.assertLess(teardown.index('WaitForPresenterDeviceRetirement('),teardown.index('gpu_retile_pipeline.Destroy('))
        self.assertIn('if (native_ps5_layout && coalesce_stages) RefreshGen5ResidentDiagnostics(presenter);',body)

        self.assertIn('diag-ps5-gpu-retile',execution.block(source,'void RefreshGen5ResidentDiagnostics(Presenter& presenter) {'))


if __name__=='__main__':unittest.main()
