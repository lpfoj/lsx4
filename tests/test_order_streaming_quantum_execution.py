"""Execute the production, fail-closed, one-immediate streaming-loop patch."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class OrderStreamingQuantum(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_exact_guards_single_immediate_and_counter_domain(self):
        header = (ROOT/'funnel-arm/src/common/order_streaming_quantum_patch.h').read_text()
        self.execute(header.replace('#pragma once', '') + r'''
#include <cassert>
#include <vector>
int main() {
 using namespace MemoryPatcher;
 std::vector<uint8_t> image(OrderStreamingOffset+OrderStreamingOriginal.size());
 std::copy(OrderStreamingOriginal.begin(),OrderStreamingOriginal.end(),image.begin()+OrderStreamingOffset);
 std::copy(OrderStreamingWaitOriginal.begin(),OrderStreamingWaitOriginal.end(),image.begin()+OrderStreamingWaitOffset);
 std::copy(OrderStreamingFrequencyOriginal.begin(),OrderStreamingFrequencyOriginal.end(),image.begin()+OrderStreamingFrequencyOffset);
 const auto original=image;
 auto make=[&](){return PrepareOrderStreamingQuantumPatch("CUSA00785","01.00","01.00",image,19200000,true,false,true);};
 auto p=make(); assert(p && original==image);
 for(size_t i=0;i<p->size();++i) if((*p)[i]!=OrderStreamingOriginal[i]) assert(i>=17 && i<21);
 assert((*p)[14]==0x48 && (*p)[15]==0x69 && (*p)[16]==0xc2);
 assert((*p)[17]==15 && (*p)[18]==0 && (*p)[19]==0 && (*p)[20]==0);
 for(size_t i=0;i<OrderStreamingOriginal.size();++i) {
   image[OrderStreamingOffset+i]^=0x80; assert(!make()); image=original;
 }
 for(size_t i=0;i<OrderStreamingWaitOriginal.size();++i) {
   image[OrderStreamingWaitOffset+i]^=0x80; assert(!make()); image=original;
 }
 for(size_t i=0;i<OrderStreamingFrequencyOriginal.size();++i) {
   image[OrderStreamingFrequencyOffset+i]^=0x80; assert(!make()); image=original;
 }
 assert(!PrepareOrderStreamingQuantumPatch("CUSA01715","01.00","01.00",image,19200000,true,false,true));
 assert(!PrepareOrderStreamingQuantumPatch("CUSA00785","01.02","01.00",image,19200000,true,false,true));
 assert(!PrepareOrderStreamingQuantumPatch("CUSA00785","01.00","",image,19200000,true,false,true));
 assert(!PrepareOrderStreamingQuantumPatch("CUSA00785","01.00","01.00",image,24000000,true,false,true));
 assert(!PrepareOrderStreamingQuantumPatch("CUSA00785","01.00","01.00",image,19200000,false,false,true));
 assert(!PrepareOrderStreamingQuantumPatch("CUSA00785","01.00","01.00",image,19200000,true,true,true));
 assert(!PrepareOrderStreamingQuantumPatch("CUSA00785","01.00","01.00",image,19200000,true,false,false));
 assert(!PrepareOrderStreamingQuantumPatch("CUSA00785","01.00","01.00",{},19200000,true,false,true));
 image.pop_back(); assert(!make()); image=original;
 std::copy(p->begin(),p->end(),image.begin()+OrderStreamingOffset); assert(make());
 // Production immediate on the verified RDTSC/raw-frequency domain.
 auto elapsed=[](uint64_t ns,uint64_t mult) {return (((ns*19200000/1000000000)<<6)*mult)/19200000;};
 assert(elapsed(100,1000000)!=0);
 for(uint64_t ns : {100ULL,2000ULL,10000ULL,100000ULL,1000000ULL}) {
   assert(elapsed(ns,OrderStreamingMultiplier)==0);
   unsigned empty=0,queue=0;
   for(unsigned n=0;n<3;++n) {
     if(elapsed(ns,OrderStreamingMultiplier)) {queue=(queue+1)%3;empty=0;}
     queue=(queue+1)%3; ++empty;
   }
   assert(empty==3 && queue==0); // all three queues checked; original wait reachable
 }
 assert(elapsed(1100000,OrderStreamingMultiplier)>0); // fairness rotation retained
}
''')

    def test_explicit_ps4_only_no_clock_or_wait_replacement(self):
        source = (ROOT/'funnel-arm/src/common/memory_patcher.cpp').read_text()
        block = source.split('#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH) && defined(__aarch64__)',1)[1].split('#endif',1)[0]
        self.assertIn('run-enable-order-streaming-fair-quantum',block)
        self.assertIn('run-enable-fex-architectural-tsc',block)
        self.assertIn('policy.guest_clock_percent == 100 && policy.cycle_skip == 0',block)
        self.assertEqual(block.count('ExecutorWriteSimplePatch('),1)
        self.assertIn('patch && ExecutorWriteSimplePatch(',block)
        for forbidden in ('sleep(', 'WaitSema(', 'SetCpuTuningPolicy(', 'memcpy('):
            self.assertNotIn(forbidden,block)
        defaults=(ROOT/'funnel-arm/src/common/title_scoped_optimization_marker.h').read_text()
        self.assertNotIn('run-enable-order-streaming-fair-quantum',defaults)

    def test_pre_entry_route_query_is_read_only_and_excludes_ps5(self):
        source=(ROOT/'src/executor/native_runtime_api.cpp').read_text()
        route=source.split('extern "C" int executor_lsx4_android_runtime_fex_selected() {',1)[1].split('}',1)[0]
        self.assertEqual(route.strip(),'return RuntimeGuestFexActive() ? 1 : 0;')
        prefix=source.split('extern "C" int executor_lsx4_android_runtime_fex_selected()',1)[0]
        self.assertIn('#if !defined(LSX4_PS5_DESKTOP_PATH)',prefix.rsplit('#endif',1)[-1])
        body=source.split('bool RuntimeGuestFexActive() {',1)[1].split('}',1)[0]
        self.assertIn('g_runtime_guest_backend.load(std::memory_order_acquire)',body)
        patcher=(ROOT/'funnel-arm/src/common/memory_patcher.cpp').read_text()
        self.assertNotIn('executor_lsx4_android_fex_signal_api_active',patcher)
        self.assertIn('executor_lsx4_android_runtime_fex_selected &&',patcher)


if __name__ == '__main__':
    unittest.main()
