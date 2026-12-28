"""Actual parse-time label helper with real scheduled/native fence owners."""
from pathlib import Path
import unittest
from tests import test_ps5_native_submission_batch_execution as native
from tests import test_exact_snapshot_retry_execution as extract

ROOT=Path(__file__).resolve().parents[1]


class ConstantReleaseLabels(unittest.TestCase):
    def execute(self,body):
        native.NativeSubmissionBatch.execute(self,body,'')

    def fixture(self):
        cpp=native.PREAMBLE+r'''
#include "gen5_submission_retirement.h"
#include "gen5_canonical_image_update.h"
#include <cstring>
#include <stdexcept>
using Ps5SubmissionRetirement=Gen5SubmissionRetirement;
alignas(16) std::array<unsigned char,32>label;
bool selected=true,writable=true;unsigned captures{},writes_observed{};
struct {std::mutex mutex;}g_runtime;
constexpr unsigned LSX4_PS5_GUEST_WRITE=2,ANDROID_LOG_INFO=1;
template<class...T>void __android_log_print(T...){}
bool Ps5AsyncSubmissionCompletionSelected(){return selected;}
bool HasLocalGuestAccessLocked(uint64_t address,size_t bytes,unsigned access){
 assert(access==LSX4_PS5_GUEST_WRITE);
 return writable&&address>=uintptr_t(label.data())&&address<=uintptr_t(label.data())+label.size()-bytes;}
void ObserveActiveSubmitWrite(uint64_t,const void*,size_t){++writes_observed;}
std::shared_ptr<Producer>captured_owner;
struct Outputs {bool overlap{};unsigned observed{};
 bool CurrentGpuVersionOverlaps(uint64_t,size_t){return overlap;}
 bool ObserveVirtual(uint64_t,size_t){++observed;assert(captured_owner);return captured_owner->AwaitRetirement();}
}g_ps5_gpu_outputs;
struct {unsigned relinquished{};bool RelinquishVirtual(uint64_t,size_t){++relinquished;return true;}}g_ps5_immutable_pages;
struct GpuGuestMemoryContext {static bool Read(){return true;}static bool Write(){return true;}};
Gen5SubmissionCapture capture=Gen5SubmissionCapture::Captured;
namespace Lsx4::Ps5Desktop {
Gen5SubmissionCapture CaptureVulkanGen5SubmissionRetirement(bool(*)(),bool(*)(),void*context,
 Gen5SubmissionRetirement&prefix,bool submit){
 assert(context&&!submit);++captures;
 if(capture==Gen5SubmissionCapture::Captured&&captured_owner)assert(prefix.Add(captured_owner));
 return capture;}}
'''
        return cpp+extract.block((ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(),
            'bool TryPublishGen5ConstantReleaseLabel(')

    def test_disjoint_32_and_64_bit_labels_do_not_retire_or_forget_inflight_gpu_work(self):
        self.execute(self.fixture()+r'''
int main(){auto s=std::make_shared<State>();s->complete=false;std::mutex mutex;
 Queue queue(std::chrono::milliseconds(1000));auto a=prepare(s,mutex);captured_owner=a.resolution.Producer();
 const std::array commands{handle<VkCommandBuffer>(11)};assert(queue.Enqueue(a.native,a.resolution,commands));
 label.fill(0xa5);const uint64_t value=0x8877665544332211ull;uint64_t observed{};
 assert(TryPublishGen5ConstantReleaseLabel(uintptr_t(label.data()),value,1));
 std::memcpy(&observed,label.data(),8);assert(observed==0xa5a5a5a544332211ull);
 assert(TryPublishGen5ConstantReleaseLabel(uintptr_t(label.data()+8),value,2));
 std::memcpy(&observed,label.data()+8,8);assert(observed==value);
 assert(captures==2&&writes_observed==2&&!s->submits&&!s->waits&&!g_ps5_gpu_outputs.observed);
 assert(captured_owner->CurrentStatus()==Producer::Status::Scheduled&&!captured_owner->CanReleaseResources());
 s->complete=true;assert(captured_owner->AwaitRetirement());queue.Close();
}
''')

    def test_overlapping_gpu_target_still_submits_and_waits_real_fence_before_cpu_write(self):
        self.execute(self.fixture()+r'''
int main(){auto s=std::make_shared<State>();s->complete=false;std::mutex mutex;
 Queue queue(std::chrono::milliseconds(1000));auto a=prepare(s,mutex);captured_owner=a.resolution.Producer();
 const std::array commands{handle<VkCommandBuffer>(11)};assert(queue.Enqueue(a.native,a.resolution,commands));
 label.fill(0xa5);g_ps5_gpu_outputs.overlap=true;std::atomic<bool>done{};
 std::thread cpu([&]{assert(TryPublishGen5ConstantReleaseLabel(uintptr_t(label.data()),0x11223344,1));done=true;});
 auto end=std::chrono::steady_clock::now()+std::chrono::seconds(5);
 while(!s->entered){assert(std::chrono::steady_clock::now()<end);std::this_thread::yield();}
 assert(!done&&label[0]==0xa5&&!captured_owner->CanReleaseResources());
 s->complete=true;cpu.join();uint32_t value{};std::memcpy(&value,label.data(),4);
 assert(done&&value==0x11223344&&s->submits==1&&s->waits==1&&g_ps5_immutable_pages.relinquished==1);
 queue.Close();}
''')

    def test_unselected_unsupported_timestamp_unaligned_and_invalid_mapping_keep_fallback(self):
        self.execute(self.fixture()+r'''
int main(){label.fill(0xa5);auto before=label;auto address=uintptr_t(label.data());
 selected=false;assert(!TryPublishGen5ConstantReleaseLabel(address,1,1)&&!captures);
 selected=true;
 for(unsigned selection:{0u,3u,4u,7u})assert(!TryPublishGen5ConstantReleaseLabel(address,1,selection));
 assert(!TryPublishGen5ConstantReleaseLabel(address+1,1,1));
 assert(!TryPublishGen5ConstantReleaseLabel(0,1,1));
 assert(!TryPublishGen5ConstantReleaseLabel(UINT64_MAX-3,1,2));
 assert(!captures);writable=false;assert(!TryPublishGen5ConstantReleaseLabel(address,1,1));
 assert(captures==1&&label==before&&!writes_observed);
}
''')

    def test_refused_and_failed_prefix_never_write_or_claim_completion(self):
        self.execute(self.fixture()+r'''
int main(){label.fill(0xa5);auto before=label;auto address=uintptr_t(label.data());
 capture=Gen5SubmissionCapture::Refused;
 assert(!TryPublishGen5ConstantReleaseLabel(address,1,1)&&label==before);
 capture=Gen5SubmissionCapture::Failed;bool threw{};
 try{(void)TryPublishGen5ConstantReleaseLabel(address,1,1);}catch(const std::runtime_error&){threw=true;}
 assert(threw&&label==before&&!writes_observed&&!g_ps5_gpu_outputs.observed);
}
''')

    def test_callsite_retains_interrupt_timestamp_and_prior_write_order(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        start=source.index('                    // No interrupt, timestamp, earlier CPU DMA/data operation')
        section=source[start:source.index('                    deferred_release_writes.push_back',start)]
        for guard in ('native_queue && queue==0u','interrupt_selection==0u || interrupt_selection==3u',
            'deferred_dma_writes.empty()','deferred_data_writes.empty()',
            'deferred_release_writes.empty()','deferred_release_interrupts.empty()'):
            self.assertIn(guard,section)
        self.assertNotIn('PostGraphics',section)
        helper=extract.block(source,'bool TryPublishGen5ConstantReleaseLabel(')
        self.assertNotIn('PostGraphics',helper)
        self.assertNotIn('suspend_point.Finish',helper)
        self.assertNotIn('retirement_sidecar[',helper)
        self.assertLess(helper.index('Gen5PrepareCanonicalHostWrite('),helper.index('std::memcpy('))


if __name__=='__main__':unittest.main()
