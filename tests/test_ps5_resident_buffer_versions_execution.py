"""Native-fence, lifetime, full-ticket and CPU-observer buffer-version contracts.

These execute production headers with concrete Vulkan-PFN doubles, not a phone
or FPS claim. The whole renderer producer/consumer wiring has separate gates.
"""
from pathlib import Path
import unittest
from tests import test_ps5_queued_vulkan_fence_execution as fence

ROOT = Path(__file__).resolve().parents[1]


class ResidentBufferVersions(unittest.TestCase):
    execute = fence.QueuedVulkanFence.execute

    def fixture(self):
        return fence.QueuedVulkanFence().fixture() + '\n#include "' + (
            ROOT/'src/executor/ps5_desktop/gen5_resident_buffer_versions.h').as_posix() + '"\n#include "' + (
            ROOT/'src/executor/ps5_desktop/gen5_protected_sampled_cache.h').as_posix() + '"\n' + r'''
struct Resource {VkBuffer buffer{};void*map{};size_t size{};};
struct Delete {std::shared_ptr<State>s;unsigned*dropped{};
 void operator()(Resource&r)const noexcept {assert(!s->accepted);if(r.buffer)++*dropped;r={};}};
using Cache=Gen5ResidentBufferVersions<Resource,Delete,Native,4>;
using Budget=Gen5ProtectedSampledCache<std::array<uint64_t,4>,Resource,Delete,4>;
Gen5ProtectedOutputTicket ticket{(void*)17,1,0x10000,4096,71};
struct Env {
 std::shared_ptr<State>s=std::make_shared<State>();std::mutex queue;unsigned dropped{};
 Budget budget;Native::Prepared prepared=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);
 std::array<uint8_t,4096>data{};Resource resource{H<VkBuffer>(41),data.data(),data.size()};
 Cache::Reservation reserve(){auto credit=budget.ReserveExternal(1,8192,Delete{s,&dropped});
  return Cache::Reserve({ticket.address,ticket.bytes,1,3},std::move(credit),prepared,Delete{s,&dropped});}
 void submit(){assert(prepared.native->Submit(prepared.resolution,commands)==VK_SUCCESS);}
};
'''

    def test_gpu_consumers_do_not_wait_or_read_cpu_and_pin_concrete_retirement(self):
        self.execute(self.fixture()+r'''
int main(){Env e;Cache c;auto p=e.reserve();assert(p&&!p->GpuReadable());
 assert(!c.Find(ticket.address,4096,1,1,16,[](auto){return true;}));
 p->TransferCommitted(e.resource,ticket);assert(!e.resource.buffer);e.submit();c.PublishAccepted(p);
 auto in=c.Find(ticket.address,4096,1,1,16,[](const auto&t){return t.version==1&&t.mapping_owner==71;});
 assert(in&&in->ResourceValue().buffer==H<VkBuffer>(41)&&!e.s->waits&&!e.s->idles);
 auto next=in;std::weak_ptr<const Cache::Owner>weak=p;p.reset();c.ClearLookup();in.reset();
 assert(!weak.expired()&&!e.dropped&&!e.s->waits);next.reset();
 assert(weak.expired()&&e.dropped==1&&e.s->waits==1&&!e.s->live);}
''')

    def test_subrange_shape_usage_generation_alignment_and_full_physical_ticket(self):
        self.execute(self.fixture()+r'''
int main(){Env e;Cache c;auto p=e.reserve();p->TransferCommitted(e.resource,ticket);e.submit();c.PublishAccepted(p);
 unsigned checks{};auto validate=[&](const auto&t){++checks;assert(t.address==0x10000&&t.bytes==4096);return t.mapping_owner==71;};
 assert(c.Find(0x10100,512,1,2,256,validate));assert(checks==1);
 assert(!c.Find(0x10101,512,1,2,256,validate));assert(!c.Find(0x11000,4,1,1,4,validate));
 assert(!c.Find(0x10000,4097,1,1,4,validate));assert(!c.Find(0x10000,4096,2,1,4,validate));
 assert(!c.Find(0x10000,4096,1,4,4,validate));assert(!c.Find(UINT64_MAX-3,8,1,1,4,validate));
 assert(!c.Find(0x10000,1,1,1,3,validate));assert(checks==1&&!e.s->waits);
 assert(!c.Find(0x10000,4096,1,1,4,[](auto){return false;}));}
''')

    def test_cpu_observer_waits_same_native_fence_and_receives_actual_output(self):
        self.execute(self.fixture()+r'''
int main(){Env e;auto p=e.reserve();p->TransferCommitted(e.resource,ticket);e.s->release=false;
 std::atomic<bool>done{};std::thread cpu([&]{assert(p->ConsumeAfterRetirement(&e,[](void*o,auto bytes)noexcept{
  auto&e=*static_cast<Env*>(o);assert(bytes.size()==4096&&bytes[19]==0x93);assert(!e.s->accepted);return true;}));done=true;});
 e.submit();until([&]{return e.s->entered.load();});assert(!done&&e.s->waits==1);
 e.data[19]=0x93;e.s->release=true;cpu.join();assert(done&&!e.s->live&&!e.s->idles);
 assert(p->ConsumeAfterRetirement(nullptr,[](void*,auto b)noexcept{return b[19]==0x93;}));
 assert(e.s->waits==1);}
''')

    def test_cpu_fault_before_allocation_transfer_waits_preparation_without_locking_transfer(self):
        self.execute(self.fixture()+r'''
int main(){Env e;auto p=e.reserve();std::atomic<bool>entered{},done{};
 std::thread cpu([&]{entered=true;assert(p->ConsumeAfterRetirement(nullptr,
  [](void*,auto b)noexcept{return b.size()==4096&&b[5]==81;}));done=true;});
 until([&]{return entered.load();});assert(!done&&!e.s->submits&&!e.s->waits);
 e.data[5]=81;p->TransferCommitted(e.resource,ticket);e.submit();cpu.join();
 assert(done&&e.s->waits==1&&!e.s->live);}
''')

    def test_new_version_never_mutates_old_pinned_allocation_or_mints_old_ticket(self):
        self.execute(self.fixture()+r'''
int main(){Env a,b;Cache c;auto x=a.reserve(),y=b.reserve();x->TransferCommitted(a.resource,ticket);a.submit();c.PublishAccepted(x);
 auto old=c.Find(0x10000,4096,1,1,1,[](auto t){return t.version==1;});
 auto newer=ticket;newer.version=2;b.data[0]=29;y->TransferCommitted(b.resource,newer);b.submit();c.PublishAccepted(y);
 assert(!c.Find(0x10000,4096,1,1,1,[](auto t){return t.version==1;}));
 auto now=c.Find(0x10000,4096,1,1,1,[](auto t){return t.version==2;});assert(now&&old&&old!=now);
 assert(old->ResourceValue().map==a.data.data()&&now->ResourceValue().map==b.data.data()&&!a.data[0]);
 c.Prune([](auto){return false;});assert(old->ResourceValue().map==a.data.data()&&!a.dropped&&!b.dropped);}
''')

    def test_device_close_freezes_bytes_before_native_release_and_no_late_device_access(self):
        self.execute(self.fixture()+r'''
int main(){Env e;Cache c;auto p=e.reserve();p->TransferCommitted(e.resource,ticket);e.data[127]=73;e.submit();c.PublishAccepted(p);
 assert(p->FreezeForDeviceClose()&&p->NativeObjectsClosed()&&e.dropped==1&&!e.s->live&&!p->GpuReadable());
 c.ClearLookup();e.s->dead=true;e.data.fill(0);
 assert(p->ConsumeAfterRetirement(nullptr,[](void*,auto b)noexcept{return b.size()==4096&&b[127]==73;}));
 assert(p->FreezeForDeviceClose());p.reset();assert(e.dropped==1);}
''')

    def test_failed_native_content_never_publishes_or_becomes_gpu_readable(self):
        self.execute(self.fixture()+r'''
int main(){for(bool lost:{false,true}){Env e;Cache c;auto p=e.reserve();p->TransferCommitted(e.resource,ticket);
 e.s->wait=lost?VK_ERROR_DEVICE_LOST:VK_ERROR_OUT_OF_HOST_MEMORY;e.s->idle=VK_SUCCESS;e.submit();
 unsigned calls{};assert(!p->ConsumeAfterRetirement(&calls,[](void*o,auto)noexcept{++*static_cast<unsigned*>(o);return true;}));
 assert(!calls&&!p->GpuReadable());c.PublishAccepted(p);assert(!c.Find(0x10000,4096,1,1,1,[](auto){return true;}));
 assert(!p->FreezeForDeviceClose()&&p->NativeObjectsClosed()&&e.dropped==1);e.s->dead=true;p.reset();}}
''')

    def test_original_budget_is_shared_and_uncommitted_refusal_preserves_local_owner(self):
        self.execute(self.fixture()+r'''
int main(){Env e;std::array<std::shared_ptr<const void>,4>credits;
 for(auto&c:credits){c=e.budget.ReserveExternal(1,8192,Delete{e.s,&e.dropped});assert(c);}
 assert(!e.reserve());credits[0].reset();auto p=e.reserve();assert(p);
 p.reset();assert(e.resource.buffer&&e.resource.map&&!e.dropped&&!e.s->submits);
 // A buffer reserve consumes an ORIGINAL image owner slot, not another cache budget.
 credits[0]=e.budget.ReserveExternal(1,8192,Delete{e.s,&e.dropped});assert(credits[0]);
 assert(!e.budget.Reserve({1,2,3,4},1,4096,Delete{e.s,&e.dropped}));}
''')


if __name__ == '__main__':
    unittest.main()
