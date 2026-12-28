"""Row dispatch/address arithmetic against the original full-byte oracle."""
from pathlib import Path
import re
import unittest
import test_exact_snapshot_retry_execution as execution
ROOT = Path(__file__).resolve().parents[1]

class RowDetile(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_dispatch_limits_and_complete_unique_dword_coverage(self):
        self.execute('#include "' + (ROOT/'src/executor/ps5_desktop/gen5_gpu_detile_plan.h').as_posix() + '"\n' + r'''
#include <cassert>
#include <cstring>
using namespace Lsx4::Ps5Desktop;
int main() {
 for(unsigned mode:{24u,27u})for(unsigned b:{1u,2u,4u,8u,16u})
 for(auto shape:{std::pair{4u,1u},std::pair{16u,17u},std::pair{516u,259u},
                std::pair{1920u,1080u},std::pair{3840u,2160u},std::pair{4100u,33u}}) {
    auto [w,h]=shape;
    unsigned depth=w==16?9u:1u, bits=16u-std::countr_zero(b);
    const auto bw=1u<<((bits+1u)/2u),bh=1u<<(bits/2u);
    const size_t slice=size_t((w+bw-1)/bw)*((h+bh-1)/bh)*65536u;
    const size_t linear=size_t(w)*h*b*depth;
    Gen5GpuDetilePlan p;assert(MakeGen5GpuDetilePlan(mode,w,h,b,slice*depth,linear,p,depth));
    const std::array<unsigned,3> limits{65535,65535,65535};
    const auto dispatch=MakeGen5GpuDetileDispatch(p,limits,true);
    assert(dispatch&&dispatch.rows&&dispatch.groups[1]==h&&dispatch.groups[2]==depth);
    std::vector<unsigned char> visits(p.word_count);
    const unsigned row_words=(w*b)>>2,element_shift=std::countr_zero(b);
    for(unsigned z=0;z<depth;++z)for(unsigned y=0;y<h;++y)
    for(unsigned row_word=0;row_word<dispatch.groups[0]*128;++row_word) {
      if(row_word>=row_words)continue;
      const auto word=(z*h+y)*row_words+row_word;
      assert(word<p.word_count&&visits[word]++==0);
      const auto row_byte=row_word<<2;
      const auto row_xor=p.tables[w+y]^p.tables[w+2*h+z];
      const auto row_base=z*p.source_slice_bytes+p.tables[w+h+y];
      for(unsigned i=0;i<4;++i) {
        const auto byte=row_byte+i,x=byte>>element_shift;
        const auto address=row_base+(p.tables[x]^row_xor)+(byte&(b-1));
        assert(address<p.source_bytes);
        assert(address==Gen5DetileSourceByte(p,word*4+i));
        if(b>=4&&i==0)assert(address%4==0);
      }
    }
    for(auto v:visits)assert(v==1);
    const auto flat=MakeGen5GpuDetileDispatch(p,limits,false);
    assert(flat&&!flat.rows);
    assert(std::uint64_t(flat.groups[0])*flat.groups[1]*128>=p.word_count);
    // If even a single axis is unavailable no partial image is dispatched.
    for(unsigned axis=0;axis<3;++axis) {
      auto denied=limits;denied[axis]=0;
      assert(!MakeGen5GpuDetileDispatch(p,denied,true));
    }
    auto small=limits;small[1]=h>1?h-1:1;
    const auto fallback=MakeGen5GpuDetileDispatch(p,small,true);
    if(h>1)assert(!fallback.rows);
    assert(fallback); // Full original flattened route fits this device.
    if(depth>1) {
      small=limits;small[2]=depth-1;
      assert(!MakeGen5GpuDetileDispatch(p,small,true).rows);
    }
 }
 Gen5GpuDetilePlan p;assert(MakeGen5GpuDetilePlan(27,16384,1,4,8388608,65536,p));
 assert(!MakeGen5GpuDetileDispatch(p,{1,1,1},true));
 assert(MakeGen5GpuDetileDispatch(p,{1,128,1},true));
}
''')

    def test_production_pipeline_ownership_bounds_and_independent_oracles(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        for name,jobname in [('bool ExecuteVulkanGen5ComputeImages(', 'compute_detile_jobs'),
                             ('bool ExecuteVulkanGen5Graphics(', 'gpu_detile_jobs')]:
            body=execution.block(text,name)
            self.assertIn('MakeGen5GpuDetileDispatch(job.plan,',body)
            self.assertIn('limits.maxComputeWorkGroupCount[2]',body)
            self.assertIn('detile_pipeline.Ensure(g_driver_dispatch,presenter.device,job.dispatch.rows)',body)
            self.assertIn('vkCmdDispatch(command_buffer,gx,job.dispatch.groups[1],job.dispatch.groups[2]);',body)
            self.assertIn('presenter.gpu_detile_rows_pipeline:presenter.gpu_detile_pipeline).set_layout',body)
            self.assertIn('const auto layout=detile_pipeline.layout;',body)
            self.assertIn('if(verified>=16u)continue;',body)
            self.assertIn('p.linear_bytes)==0',body)
            self.assertIn('presenter.gpu_detile_rows_failed|=job.dispatch.rows',body)
            oracle='if(presenter.gpu_detile_verify)' if 'ComputeImages' in name else 'if(presenter.gpu_detile_verify && !deferred_submission)'
            self.assertLess(body.index('SubmitCommandBuffersAndRetire('),body.index(oracle))
            if 'Graphics' in name:
                self.assertIn('pool_resources_retired=!deferred_submission;',body[:body.index(oracle)])
        self.assertIn('!presenter.gpu_detile_rows_failed&&marker("diag-ps5-row-detile")',text)
        destroy=execution.block(text,'void DestroyPresenter(')
        self.assertLess(destroy.index('WaitForPresenterDeviceRetirement('),destroy.index('gpu_detile_rows_pipeline.Destroy('))
        shader=(ROOT/'src/executor/ps5_desktop/gen5_gpu_detile_rows.comp').read_text()
        code=re.sub(r'//[^\n]*','',shader)
        self.assertNotIn('/',code)
        self.assertNotIn('%',code)
        self.assertIn('if(row_word>=row_words)return;',code)
        self.assertIn('gl_WorkGroupID.y, z=gl_WorkGroupID.z',code)
        self.assertIn('uint(findMSB(p.element_bytes))',code)
        header=(ROOT/'src/executor/ps5_desktop/gen5_gpu_detile_pipeline.h').read_text()
        self.assertIn('rows?sizeof(row_code):sizeof(code),rows?row_code:code',header)
        self.assertIn('VK_SHADER_STAGE_COMPUTE_BIT,0,28',header)
        words=re.findall(r'0x([\da-f]{8})u',(ROOT/'src/executor/ps5_desktop/gen5_gpu_detile_rows_spirv.inc').read_text())
        self.assertEqual(words[:2],['07230203','00010000'])
        self.assertLess(len(words),1000)

if __name__=='__main__':unittest.main()
