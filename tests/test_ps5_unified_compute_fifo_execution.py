from pathlib import Path
import unittest
from tests import test_ps5_native_submission_batch_execution as batch
from tests import test_exact_snapshot_retry_execution as extract

ROOT=Path(__file__).resolve().parents[1]
PREAMBLE=batch.PREAMBLE+r'''
#include "gen5_resident_buffer_versions.h"
struct Resource {VkBuffer buffer{};void*map{};size_t size{};};
struct Delete {std::shared_ptr<State>state;unsigned*dropped{};
 void operator()(Resource&r)const noexcept {
  const std::lock_guard lock{state->mutex};
  for(const auto&[f,busy]:state->fences)assert(!busy);
  if(r.buffer)++*dropped;r={};
 }};
using Cache=Gen5ResidentBufferVersions<Resource,Delete,Native>;
Gen5ProtectedOutputTicket ticket{(void*)17,1,0x10000,4096,71};
'''

class UnifiedComputeFifo(unittest.TestCase):
    execute=batch.NativeSubmissionBatch.execute

    def test_scheduled_compute_graphics_compute_share_real_fifo_and_one_real_fence(self):
        self.execute(r'''
int main(){auto s=std::make_shared<State>();std::mutex mutex;unsigned dropped{};
 Queue queue(std::chrono::milliseconds(1000));Cache cache;
 auto compute=prepare(s,mutex);auto producer=compute.resolution.Producer();
 std::array<uint8_t,4096>data{};data[17]=0x49;
 auto owner=Cache::Reserve({ticket.address,4096,1,3},std::make_shared<int>(1),compute,Delete{s,&dropped});
 Resource resource{handle<VkBuffer>(41),data.data(),4096};owner->TransferCommitted(resource,ticket);
 const std::array first{handle<VkCommandBuffer>(21)};
 assert(queue.Enqueue(compute.native,compute.resolution,first));
 assert(producer->CurrentStatus()==Producer::Status::Scheduled&&!producer->CanReleaseResources());
 assert(!owner->GpuReadable()&&!owner->GpuReadable(queue.Domain()+1));
 assert(owner->GpuReadable(queue.Domain()));cache.PublishAccepted(owner,queue.Domain());
 unsigned validations{};
 auto validate=[&](const auto&t){++validations;return t.gate==ticket.gate && t.version==ticket.version &&
  t.address==ticket.address && t.bytes==ticket.bytes && t.mapping_owner==ticket.mapping_owner;};
 assert(!cache.Find(0x10000,4096,1,1,4,validate));
 assert(!cache.Find(0x10000,4096,1,1,4,validate,queue.Domain()+1));
 assert(!cache.Find(0x10000,4096,1,1,4,[](auto){return false;},queue.Domain()));
 auto pin=cache.Find(0x10100,256,1,2,256,validate,queue.Domain());
 assert(pin&&pin->ResourceValue().buffer==handle<VkBuffer>(41));
 cache.Prune(validate,queue.Domain());assert(!s->submits&&!s->waits&&!dropped);
 auto graphics=prepare(s,mutex);auto graphics_done=graphics.resolution.Producer();
 auto next_compute=prepare(s,mutex);auto next_done=next_compute.resolution.Producer();
 const std::array second{handle<VkCommandBuffer>(22)},third{handle<VkCommandBuffer>(23)};
 assert(queue.Enqueue(graphics.native,graphics.resolution,second));
 assert(queue.Enqueue(next_compute.native,next_compute.resolution,third));
 assert(!s->submits&&!s->waits&&!producer->CanReleaseResources());
 // Actual CPU observation, unlike GPU borrowing, submits the exact FIFO and
 // waits on its concrete fence before exposing bytes. No fabricated success.
 assert(owner->ConsumeAfterRetirement(nullptr,[](void*,auto b)noexcept{return b.size()==4096&&b[17]==0x49;}));
 assert(s->submits==1&&s->waits==1);
 assert((s->commands==std::vector<VkCommandBuffer>{first[0],second[0],third[0]}));
 assert(graphics_done->AwaitRetirement()&&next_done->AwaitRetirement());
 assert(owner->GpuReadable()&&validations>=2);
 cache.ClearLookup();owner.reset();assert(!dropped);pin.reset();assert(dropped==1);
 queue.Close();compute.native.reset();graphics.native.reset();next_compute.native.reset();
 producer.reset();graphics_done.reset();next_done.reset();assert(s->fences.empty());
}
''',PREAMBLE)

    def test_scheduled_native_failure_never_exposes_bytes_or_becomes_retirement(self):
        self.execute(r'''
int main(){auto s=std::make_shared<State>();std::mutex mutex;unsigned dropped{};
 Queue queue(std::chrono::milliseconds(1000));Cache cache;auto compute=prepare(s,mutex);
 auto producer=compute.resolution.Producer();std::array<uint8_t,4096>data{};
 auto owner=Cache::Reserve({ticket.address,4096,1,3},std::make_shared<int>(1),compute,Delete{s,&dropped});
 Resource resource{handle<VkBuffer>(41),data.data(),4096};owner->TransferCommitted(resource,ticket);
 const std::array command{handle<VkCommandBuffer>(21)};
 assert(queue.Enqueue(compute.native,compute.resolution,command));
 cache.PublishAccepted(owner,queue.Domain());s->result=VK_ERROR_OUT_OF_HOST_MEMORY;queue.Flush();
 assert(!owner->GpuReadable()&&!owner->GpuReadable(queue.Domain()));
 unsigned consumed{};assert(!owner->ConsumeAfterRetirement(&consumed,[](void*p,auto)noexcept{
  ++*static_cast<unsigned*>(p);return true;}));assert(!consumed&&!s->waits);
 assert(!cache.Find(0x10000,4096,1,1,4,[](auto){return true;},queue.Domain()));
 cache.Prune([](auto){return true;},queue.Domain());owner.reset();assert(dropped==1);
 queue.Close();compute.native.reset();producer.reset();assert(s->fences.empty());
}
''',PREAMBLE)

    def test_actual_renderer_wires_all_consumer_roles_and_truthful_buffer_usage(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        queue=extract.block(text,'Gen5DeferOutputResult QueueGen5ResidentComputeBuffers(')
        self.assertIn('g_gen5_native_batch->Enqueue(prepared.native,prepared.resolution,commands)',queue)
        self.assertIn('cohort->draws.front().submitted=!scheduled',queue)
        self.assertIn('PublishAccepted(owners[n],domain)',queue)
        self.assertIn('resources.reuse_buffers=presenter.reference_combat_flow',queue)
        domain=extract.block(text,'std::uintptr_t Gen5ResidentBufferQueueDomain(')
        self.assertIn('presenter.reference_combat_flow && presenter.resident_buffer_flow',domain)
        compute=extract.block(text,'bool ExecuteVulkanGen5ComputeBuffers(')
        self.assertIn('shared_compute_allocations ? presenter.retired_buffers : presenter.retired_compute_buffers',compute)
        create=extract.block(compute,'[&](const std::uint64_t guest_address,')
        self.assertIn('VK_BUFFER_USAGE_VERTEX_BUFFER_BIT',create)
        self.assertIn('nullptr, 0, host.size,\n                host.usage,',create)
        for name in ('bool BorrowGen5ResidentReadonlyBuffer(', 'bool BorrowGen5ResidentVertexBuffer('):
            if name in text:self.assertIn('Gen5ResidentBufferQueueDomain(presenter)',extract.block(text,name))
        self.assertEqual(text.count('presenter.resident_buffers.Find('),4)

if __name__=='__main__':unittest.main()
