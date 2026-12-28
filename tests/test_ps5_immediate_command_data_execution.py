"""Real command-data publisher, including native GPU overlap and OFF fallback."""
from pathlib import Path
from tests import test_ps5_constant_release_labels_execution as labels
from tests import test_exact_snapshot_retry_execution as extract

ROOT=Path(__file__).resolve().parents[1]


class ImmediateCommandData(labels.ConstantReleaseLabels):
    def fixture(self):
        return super().fixture()+extract.block(
            (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(),
            'bool TryPublishGen5ImmediateDataWrite(')

    def test_contiguous_and_repeated_address_stores_leave_disjoint_gpu_work_inflight(self):
        self.execute(self.fixture()+r'''
int main(){auto s=std::make_shared<State>();s->complete=false;std::mutex mutex;
 Queue queue(std::chrono::milliseconds(1000));auto a=prepare(s,mutex);captured_owner=a.resolution.Producer();
 const std::array commands{handle<VkCommandBuffer>(11)};assert(queue.Enqueue(a.native,a.resolution,commands));
 const std::array<uint32_t,3>values{0x11223344,0x55667788,0x99aabbcc};
 label.fill(0xa5);assert(TryPublishGen5ImmediateDataWrite(uintptr_t(label.data()),values,true));
 assert(std::memcmp(label.data(),values.data(),12)==0&&label[12]==0xa5);
 assert(writes_observed==3&&!s->submits&&!s->waits);
 label.fill(0xa5);assert(TryPublishGen5ImmediateDataWrite(uintptr_t(label.data()),values,false));
 uint32_t last{};std::memcpy(&last,label.data(),4);assert(last==values.back()&&label[4]==0xa5);
 assert(writes_observed==6&&!s->submits&&!s->waits&&captured_owner->CurrentStatus()==Producer::Status::Scheduled);
 s->complete=true;assert(captured_owner->AwaitRetirement());queue.Close();}
''')

    def test_overlapping_output_waits_before_any_packet_store(self):
        self.execute(self.fixture()+r'''
int main(){auto s=std::make_shared<State>();s->complete=false;std::mutex mutex;
 Queue queue(std::chrono::milliseconds(1000));auto a=prepare(s,mutex);captured_owner=a.resolution.Producer();
 const std::array commands{handle<VkCommandBuffer>(11)};assert(queue.Enqueue(a.native,a.resolution,commands));
 const std::array<uint32_t,2>values{1,2};label.fill(0xa5);g_ps5_gpu_outputs.overlap=true;
 std::atomic<bool>done{};std::thread cpu([&]{assert(TryPublishGen5ImmediateDataWrite(uintptr_t(label.data()),values,true));done=true;});
 auto end=std::chrono::steady_clock::now()+std::chrono::seconds(5);
 while(!s->entered){assert(std::chrono::steady_clock::now()<end);std::this_thread::yield();}
 assert(!done&&label[0]==0xa5&&!writes_observed&&!captured_owner->CanReleaseResources());
 s->complete=true;cpu.join();assert(done&&std::memcmp(label.data(),values.data(),8)==0&&s->waits==1);
 queue.Close();}
''')

    def test_noop_off_alignment_range_and_capture_refusals_keep_memory_unchanged(self):
        self.execute(self.fixture()+r'''
int main(){label.fill(0xa5);const auto before=label;const auto address=uintptr_t(label.data());
 const std::array<uint32_t,2>values{1,2};selected=false;
 assert(!TryPublishGen5ImmediateDataWrite(address,values,true)&&!captures);
 selected=true;assert(TryPublishGen5ImmediateDataWrite(0,{},true)&&!captures);
 assert(!TryPublishGen5ImmediateDataWrite(address+1,values,true)&&!captures);
 assert(!TryPublishGen5ImmediateDataWrite(UINT64_MAX-3,values,true)&&!captures);
 writable=false;assert(!TryPublishGen5ImmediateDataWrite(address,values,true));writable=true;
 capture=Gen5SubmissionCapture::Refused;assert(!TryPublishGen5ImmediateDataWrite(address,values,true));
 capture=Gen5SubmissionCapture::Failed;bool failed{};
 try{(void)TryPublishGen5ImmediateDataWrite(address,values,true);}catch(const std::runtime_error&){failed=true;}
 assert(failed&&label==before&&!writes_observed&&!g_ps5_gpu_outputs.observed);
}
''')

    def test_caller_never_reorders_earlier_deferred_cpu_operations_or_posts_completion(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        start=source.index('                // Match the verified reference\'s parse-time CP data stores.')
        section=source[start:source.index('            } else {\n                ++data_write_failures;',start)]
        for guard in ('native_queue && queue==0u','deferred_dma_writes.empty()',
                      'deferred_data_writes.empty()','deferred_release_writes.empty()',
                      'deferred_release_interrupts.size()<=Ps5SubmissionRetirement::EndOfPipeInterruptLimit'):
            self.assertIn(guard,section)
        self.assertIn('if(!published)deferred_data_writes.push_back',section)
        self.assertNotIn('PostGraphics',section)
        helper=extract.block(source,'bool TryPublishGen5ImmediateDataWrite(')
        self.assertIn('volatile std::uint32_t',helper)
        self.assertNotIn('PostGraphics',helper)
        self.assertNotIn('sidecar',helper)
