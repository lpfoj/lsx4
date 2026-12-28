"""Native execution of pending-retile coverage, actual converter and publication."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp'
HEADER = ROOT/'src/executor/ps5_desktop/gen5_pending_retile_publication.h'
PREAMBLE = '#include "'+HEADER.as_posix()+'"\n' + r'''
#include <cassert>
#include <cstring>
#include <vector>
#include <utility>
using namespace Lsx4::Ps5Desktop;
inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}
inline int __builtin_popcount(unsigned v){return std::popcount(v);}
'''


class PendingRetilePublication(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_optional_proof_oracle_allocation_failure_and_actual_gpu_use_witness(self):
        self.execute(PREAMBLE + r'''
#include <cstdlib>
static bool fail_next_allocation=false;
void* operator new(std::size_t size) {
 if(fail_next_allocation){fail_next_allocation=false;throw std::bad_alloc();}
 if(auto* p=std::malloc(size?size:1))return p;throw std::bad_alloc();
}
void operator delete(void* p) noexcept {std::free(p);}
int main() {
 Gen5GpuDetilePlan plan;assert(MakeGen5GpuRetilePlan(27,128,128,4,65536,65536,plan));
 Gen5PendingRetileCoverageCache cache;
 fail_next_allocation=true;assert(!cache.FindCoverage(plan)&&cache.Count()==0&&!fail_next_allocation);
 auto pin=cache.FindCoverage(plan);assert(pin);
 fail_next_allocation=true;assert(cache.FindCoverage(plan)==pin&&fail_next_allocation);fail_next_allocation=false;
 Gen5SnapshotScratch scratch;Gen5PendingRetileVerification verification;
 std::vector<uint8_t> gpu(65536,0x31),output(65536);Gen5PendingRetileCandidate candidate{gpu,true,pin};
 unsigned cpu_calls=0;bool fail_oracle=true,write_ok=true,used=true;
 auto read=[&](std::span<uint8_t> dst){std::fill(dst.begin(),dst.end(),0x91);
  fail_next_allocation=fail_oracle;return true;};
 auto cpu=[&](std::span<uint8_t> dst){++cpu_calls;std::fill(dst.begin(),dst.end(),0x31);return true;};
 auto write=[&](std::span<const uint8_t> src){std::memcpy(output.data(),src.data(),src.size());return write_ok;};
 assert(Gen5PublishFreshPendingRetiledBytes(scratch,65536,false,true,candidate,verification,read,cpu,write,&used));
 assert(!used&&cpu_calls==1&&verification.remaining==16&&!verification.disabled&&output==gpu);
 fail_oracle=false;verification.remaining=0;used=false;
 assert(Gen5PublishFreshPendingRetiledBytes(scratch,65536,false,true,candidate,verification,read,cpu,write,&used));
 assert(used&&cpu_calls==1&&output==gpu);
 write_ok=false;used=true;
 assert(!Gen5PublishFreshPendingRetiledBytes(scratch,65536,false,true,candidate,verification,read,cpu,write,&used)&&!used);
}
''')

    def test_actual_cpu_converter_vs_shader_dwords_fresh_padding_and_no_repeated_retile(self):
        source = SOURCE.read_text()
        functions = '\n'.join(execution.block(source, name) for name in (
            'bool GetGen5SwizzlePattern(', 'std::size_t Gen5GuestImageStorageBytes(',
            'bool TransformGen5GuestImage('))
        self.execute(PREAMBLE + functions + r'''
int main() {
 Gen5PendingRetileCoverageCache cache;
 unsigned cases=0,partial=0,complete=0;
 for(unsigned mode:{24u,27u})for(unsigned b:{4u,8u,16u})
 for(auto shape:{std::pair{128u,128u},std::pair{256u,256u},
                 std::pair{640u,360u},std::pair{1920u,1080u}}) {
  auto [w,h]=shape;
  size_t guest=Gen5GuestImageStorageBytes(w,h,mode,b),linear=size_t(w)*h*b;
  Gen5GpuDetilePlan plan;
  assert(MakeGen5GpuRetilePlan(mode,w,h,b,guest,linear,plan));
  auto coverage=cache.FindCoverage(plan);assert(coverage&&coverage->ValidFor(guest));
  assert(cache.FindCoverage(plan)==coverage); // immutable exact-key hit, no enumeration.
  assert(coverage->complete==(guest==linear));
  if(coverage->complete)++complete;else ++partial;
  if(mode==27&&w==640&&h==360&&b==4) {
   assert(guest==983040&&linear==921600&&coverage->runs.size()==81);
  }
  if(mode==27&&w==640&&h==360&&b==8)assert(coverage->runs.size()==241);
  std::vector<uint8_t> input(linear),gpu(guest,0x96),before(guest),after(guest);
  for(size_t i=0;i<linear;++i)input[i]=uint8_t(i*97u^(i>>8)^cases);
  for(size_t i=0;i<guest;++i){before[i]=uint8_t(i*13u);after[i]=uint8_t(i*29u+0x31);}
  // Execute the shader's actual address expression, not a host retile helper.
  std::vector<bool> written(guest/4);
  for(uint32_t word=0;word<plan.word_count;++word) {
   uint32_t byte=word*4,z=byte/plan.linear_slice_bytes,local=byte%plan.linear_slice_bytes;
   uint32_t pixel=local/b,x=pixel%w,y=pixel/w;
   uint32_t address=z*plan.source_slice_bytes+
    (plan.tables[x]^plan.tables[w+y]^plan.tables[w+2*h+z])+
    plan.tables[w+h+y]+local%b;
   assert(address%4==0&&size_t(address)+4<=guest&&!written[address/4]);
   written[address/4]=true;std::memcpy(gpu.data()+address,input.data()+byte,4);
  }
  size_t run_bytes=0;
  for(auto run:coverage->runs)for(size_t i=run.offset;i<run.offset+run.bytes;i+=4) {
   assert(written[i/4]);run_bytes+=4;written[i/4]=false;
  }
  assert(run_bytes==linear);for(bool bit:written)assert(!bit);
  auto reference=after;
  assert(TransformGen5GuestImage(false,input,reference,mode,w,h,b,true,0,false,false,false));
  Gen5SnapshotScratch scratch;Gen5PendingRetileVerification verification;
  Gen5PendingRetileCandidate candidate{gpu,true,coverage};
  unsigned reads=0,transforms=0,writes=0;std::vector<uint8_t> published;
  auto read=[&](std::span<uint8_t> dst){++reads;assert(dst.size()==guest);
   std::memcpy(dst.data(),after.data(),guest);return true;};
  auto transform=[&](std::span<uint8_t> dst){++transforms;
   return TransformGen5GuestImage(false,input,dst,mode,w,h,b,true,0,false,false,false);};
  auto write=[&](std::span<const uint8_t> src){++writes;published.assign(src.begin(),src.end());return true;};
  for(unsigned n=0;n<17;++n) {
   assert(Gen5PublishFreshPendingRetiledBytes(scratch,guest,n%2,true,candidate,verification,read,transform,write));
   assert(published==reference&&!verification.disabled);
  }
  assert(reads==17&&writes==17&&transforms==16&&verification.remaining==0);
  // Fresh padding changed AFTER shader execution. GPU poison must never win.
  for(size_t i=0;i<guest;++i)if(reference[i]==after[i]&&before[i]!=after[i])
   assert(published[i]==after[i]);
  // A real output error falls back to the actual CPU bytes and latches OFF.
  verification={};gpu[coverage->runs.front().offset]^=1;
  assert(Gen5PublishFreshPendingRetiledBytes(scratch,guest,true,true,candidate,verification,read,transform,write));
  assert(verification.disabled&&published==reference);
  gpu[coverage->runs.front().offset]^=1;
  auto prior=transforms;
  assert(Gen5PublishFreshPendingRetiledBytes(scratch,guest,true,true,candidate,verification,read,transform,write));
  assert(transforms==prior+1&&published==reference);
  ++cases;
 }
 assert(cases==24&&partial&&complete&&cache.Count()<=16);
}
''')

    def test_invalid_coverage_lru_retirement_failure_no_write_and_htile_order(self):
        self.execute(PREAMBLE + r'''
int main() {
 Gen5PendingRetileCoverageCache cache;Gen5GpuDetilePlan plan;
 assert(MakeGen5GpuRetilePlan(27,128,128,4,65536,65536,plan));
 auto pin=cache.FindCoverage(plan);assert(pin&&pin->complete&&pin->runs.size()==1);
 for(unsigned n=0;n<18;++n) {
  auto next=plan;next.tables[0]^=n<<2;cache.FindCoverage(next);
 }
 assert(cache.Count()==16&&pin->ValidFor(65536)); // checked-out proof survives eviction.
 for(unsigned field=0;field<13;++field) {
  auto bad=plan;
  switch(field) {
   case 0:bad.mode=0;break;case 1:bad.width=0;break;case 2:bad.height=0;break;
   case 3:bad.depth=0;break;case 4:bad.element_bytes=2;break;
   case 5:bad.source_bytes=128u*1024u*1024u+4u;break;
   case 6:bad.linear_bytes--;break;case 7:bad.word_count--;break;
   case 8:bad.linear_slice_bytes--;break;case 9:bad.source_slice_bytes--;break;
   case 10:bad.table_word--;break;case 11:bad.tables.pop_back();break;
   case 12:bad.tables[0]=0xfffffffdu;break;
  }
  assert(!cache.FindCoverage(bad));
 }
 auto duplicate=plan;duplicate.tables[1]=duplicate.tables[0];assert(!cache.FindCoverage(duplicate));
 std::vector<uint8_t> gpu(65536,0x31),fresh(65536,0xa7),published;
 Gen5PendingRetileCandidate candidate{gpu,true,pin};Gen5PendingRetileVerification verification;
 Gen5SnapshotScratch scratch;
 bool read_ok=true,transform_ok=true,write_ok=true;unsigned reads=0,transforms=0,writes=0;
 std::vector<unsigned> order;
 auto read=[&](std::span<uint8_t> dst){++reads;order.push_back(1);
  if(read_ok)std::memcpy(dst.data(),fresh.data(),dst.size());return read_ok;};
 auto transform=[&](std::span<uint8_t> dst){++transforms;order.push_back(2);
  std::fill(dst.begin(),dst.end(),0x31);return transform_ok;};
 auto write=[&](std::span<const uint8_t> src){++writes;order.push_back(3);
  published.assign(src.begin(),src.end());return write_ok;};
 auto run=[&](bool retired){return Gen5PublishFreshPendingRetiledBytes(scratch,65536,true,
  retired,candidate,verification,read,transform,write);};
 assert(!run(false)&&reads==0&&transforms==0&&writes==0);
 read_ok=false;assert(!run(true)&&reads==1&&transforms==0&&writes==0);read_ok=true;
 transform_ok=false;assert(!run(true)&&writes==0);transform_ok=true;
 candidate.retired=false;assert(run(true)&&writes==1&&transforms==2);
 candidate.retired=true;candidate.coverage={};assert(run(true)&&writes==2);
 candidate.coverage=pin;write_ok=false;assert(!run(true)&&writes==3);write_ok=true;
 // Publication sequences retain color/depth before HTILE; no metadata write
 // is permitted after a failed logical-plane publication.
 order.clear();assert(run(true));order.push_back(4);order.push_back(5);
 assert(order.back()==5&&order[order.size()-3]==3);
 write_ok=false;order.clear();if(run(true))order.push_back(5);
 assert(std::find(order.begin(),order.end(),5)==order.end());
 // Refuse every malformed run before reading GPU bytes or mutating fresh.
 auto damaged=std::make_shared<Gen5PendingRetileCoverage>(*pin);
 damaged->runs[0].offset=4;candidate.coverage=damaged;write_ok=true;
 auto prior=transforms;assert(run(true)&&transforms==prior+1);
 assert(published==gpu); // CPU fallback output, not an out-of-bounds GPU access.
}
''')

    def test_exact_title_marker_and_same_submission_publication_wiring(self):
        runtime=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        parser=execution.block(runtime,'bool Ps5MarkerAppliesToTitle(').replace(
            'std::fopen(path, "rb")','OpenMarker(path)')
        gate=execution.block(runtime,'bool Ps5TitleScopedDiagnosticEnabled(')
        self.execute(r'''
#include <atomic>
#include <cassert>
#include <cstdio>
#include <string>
#include <string_view>
std::atomic<bool> g_ps5_marker_title_ready{false};
std::string g_ps5_marker_title="PPSA28997_00",content="PPSA28997";
bool exists=true;unsigned opens=0;
FILE* OpenMarker(const char* path) {
 ++opens;assert(std::string(path)=="/data/user/0/app.lsx4.android/files/lsx4-home/diag-ps5-pending-gpu-retile-scoped");
 if(!exists)return nullptr;auto* file=std::tmpfile();assert(file);
 std::fwrite(content.data(),1,content.size(),file);std::rewind(file);return file;
}
''' + parser + '\n' + gate + r'''
int main() {
 const auto* marker="diag-ps5-pending-gpu-retile-scoped";
 assert(!Ps5TitleScopedDiagnosticEnabled(marker)&&opens==0);
 g_ps5_marker_title_ready=true;assert(Ps5TitleScopedDiagnosticEnabled(marker));
 for(auto s:{"","PPSA21564","PPSA289970","xPPSA28997"}){content=s;assert(!Ps5TitleScopedDiagnosticEnabled(marker));}
 content="PPSA28997";g_ps5_marker_title="PPSA02929";assert(!Ps5TitleScopedDiagnosticEnabled(marker));
 g_ps5_marker_title="PPSA28997";exists=false;assert(!Ps5TitleScopedDiagnosticEnabled(marker));
}
''')
        source=SOURCE.read_text()
        body=execution.block(source,'bool PublishGen5PendingColorsLocked(')




        self.assertEqual(body.count(
            'result = SubmitCommandBuffersAndRetire(presenter, submitted, fence, true, 1u, UINT64_C(10000000000));'),1)
        self.assertIn('Gen5SubmitJointPublication(plan,',body)
        self.assertIn('if (!plan.Ready()) return retry_old();',body)


        self.assertEqual(body.count('vkCreateFence('),2)
        self.assertIn('#if defined(LSX4_PS5_DESKTOP_PATH)\n'
                      '    if (result == VK_SUCCESS && !fence) result = vkCreateFence(presenter.device, &fence_info, nullptr, &fence);\n'
                      '#else\n'
                      '    if (result == VK_SUCCESS) result = vkCreateFence(presenter.device, &fence_info, nullptr, &fence);\n'
                      '#endif', body)
        self.assertNotIn('vkQueueSubmit(',body)
        self.assertNotIn('SeedGen5ColorRetilePadding(',body)
        self.assertLess(body.index('vkCmdCopyImageToBuffer('),body.index('vkCmdDispatch('))
        self.assertLess(body.index('vkCmdDispatch('),body.index('SubmitCommandBuffersAndRetire('))
        self.assertLess(body.index('SubmitCommandBuffersAndRetire('),body.index('Gen5PublishFreshPendingRetiledBytes('))
        self.assertLess(body.index('Gen5PublishFreshPendingRetiledBytes('),body.index('pending.htile_address, htile.data()'))
        self.assertIn('job.coverage = presenter.pending_retile_coverage.FindCoverage(job.plan.swizzle)',body)
        self.assertIn('result == VK_SUCCESS, job->coverage',body)
        self.assertIn('!retile_jobs.empty() && result != VK_ERROR_DEVICE_LOST',body)
        self.assertIn('release_retile(); total = linear_readback_total;',body)
        self.assertIn('VK_ACCESS_SHADER_WRITE_BIT',body)
        self.assertIn('VK_PIPELINE_STAGE_COMPUTE_SHADER_BIT',body)
        refresh=execution.block(source,'void RefreshGen5ResidentDiagnostics(Presenter& presenter) {')
        self.assertIn('std::chrono::seconds(2)',refresh)
        self.assertIn('Ps5TitleScopedDiagnosticEnabled("diag-ps5-pending-gpu-retile-scoped")',refresh)


if __name__=='__main__':
    unittest.main()
