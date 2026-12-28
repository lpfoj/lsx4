"""Single AMM CPU view admission, actual packet stores and original GPU fences."""
import unittest
from tests import test_ps5_private_cp_host_write_execution as private


class UnaliasedCpHostWrite(unittest.TestCase):
    execute=private.PrivateCpHostWrite.execute

    def fixture(self):
        cpp=private.PrivateCpHostWrite().fixture()
        needle='struct Mapping {unsigned protection=3;uint64_t owner_token=42;}mapping;'
        assert cpp.count(needle)==1
        cpp=cpp.replace(needle,r'''
#include "gen5_gpu_only_amm_pins.h"
struct AmmGuestMapping {uint64_t address{},byte_count{},direct_offset{};
 unsigned guest_protection{};bool automatic{};unsigned gpu_protection{};};
constexpr uint64_t Ps5DirectMemorySize=1ull<<30;
Lsx4::Ps5Desktop::Gen5GpuOnlyAmmPins g_ps5_gpu_only_amm_pins;
struct Mapping {unsigned protection=3;uint64_t owner_token=42;
 uint64_t address{},byte_count{};bool internal=true;}mapping;
''')
        needle='}}mappings;}g_runtime;'
        assert cpp.count(needle)==1
        cpp=cpp.replace(needle,'}}mappings;int amm_physical_fd=7;'
            'std::vector<AmmGuestMapping>amm_guest_mappings;}g_runtime;')
        return '#define LSX4_PS5_UNALIASED_CP_HOST_WRITES 1\n'+cpp+r'''
void setup(){mapping.address=uintptr_t(label.data());mapping.byte_count=label.size();
 g_runtime.amm_guest_mappings={{mapping.address,mapping.byte_count,0x20000,3,false,0x30}};}
auto view(uint64_t address,uint64_t bytes){return g_ps5_gpu_only_amm_pins.UniqueCpuWriteView(
 std::span<const AmmGuestMapping>{g_runtime.amm_guest_mappings},address,bytes,Ps5DirectMemorySize);}
'''

    def test_unique_shared_backing_keeps_pending_pass_and_every_packet_store(self):
        self.execute(self.fixture()+r'''
int main(){setup();const auto address=uintptr_t(label.data());
 assert(!g_ps5_output_mappings.Find(address,4,42)); // No fabricated private/GPU owner.
 assert(view(address,8));
 auto s=std::make_shared<State>();s->complete=false;std::mutex mutex;
 Queue queue(std::chrono::milliseconds(1000));auto a=prepare(s,mutex);captured_owner=a.resolution.Producer();
 const std::array commands{handle<VkCommandBuffer>(11)};assert(queue.Enqueue(a.native,a.resolution,commands));
 assert(TryPublishGen5ConstantReleaseLabel(address,0x1122334455667788ull,2));
 const std::array<uint32_t,2>values{17,29};assert(TryPublishGen5ImmediateDataWrite(address+8,values,true));
 assert(!captures&&!s->submits&&!s->waits&&g_pending_colors.active&&writes_observed==3);
 assert(std::memcmp(label.data()+8,values.data(),8)==0);
 assert(!g_ps5_output_mappings.Find(address,4,42));
 assert(captured_owner->CurrentStatus()==Producer::Status::Scheduled&&!captured_owner->CanReleaseResources());
 s->complete=true;assert(captured_owner->AwaitRetirement());queue.Close();}
''')

    def test_aliases_rights_bounds_and_mutation_gaps_keep_original_fallback(self):
        self.execute(self.fixture()+r'''
int main(){setup();const auto address=uintptr_t(label.data());label.fill(0xa5);auto before=label;
 uint32_t value=7;GpuGuestMemoryContext context;
 auto write=[&]{return GpuGuestMemoryContext::StorePrivateCommandPacket(&context,address,&value,4,0,false);};
 const auto original=g_runtime.amm_guest_mappings[0];
 // An alias of only the last requested byte still prohibits the fast store.
 g_runtime.amm_guest_mappings.push_back({address+label.size()+4096,4096,0x20003,1,false,0x10});
 assert(!view(address,4)&&!write()&&label==before);
 assert(TryPublishGen5ConstantReleaseLabel(address,7,1)&&captures==1);
 g_runtime.amm_guest_mappings.pop_back();label=before;
 g_runtime.amm_guest_mappings[0].guest_protection=1;assert(!write()&&label==before);
 g_runtime.amm_guest_mappings[0]=original;g_runtime.amm_guest_mappings[0].gpu_protection=0x40;
 assert(!write()&&label==before);g_runtime.amm_guest_mappings[0]=original;
 assert(!view(address+label.size()-2,4)&&!view(UINT64_MAX-1,4)&&!view(address,0));
 assert(!view(address,65537));
 mapping.internal=false;assert(!write());mapping.internal=true;
 --mapping.byte_count;assert(!write());++mapping.byte_count;
 g_runtime.amm_physical_fd=-1;assert(!write());g_runtime.amm_physical_fd=7;
 owns_mapping=false;assert(!write());owns_mapping=true;
 snapshot_overlap=true;assert(!write());snapshot_overlap=false;
 assert(label==before);assert(write());
 g_ps5_gpu_only_amm_pins.DisableAdmission();label=before;assert(!write()&&label==before);}
''')

    def test_real_previous_gpu_output_still_waits_and_pending_overlap_still_captures(self):
        self.execute(self.fixture()+r'''
int main(){setup();const auto address=uintptr_t(label.data());
 auto s=std::make_shared<State>();s->complete=false;std::mutex mutex;
 Queue queue(std::chrono::milliseconds(1000));auto a=prepare(s,mutex);captured_owner=a.resolution.Producer();
 const std::array commands{handle<VkCommandBuffer>(11)};assert(queue.Enqueue(a.native,a.resolution,commands));
 g_ps5_gpu_outputs.overlap=true;label.fill(0xa5);std::atomic<bool>done{};
 std::thread cpu([&]{assert(TryPublishGen5ConstantReleaseLabel(address,31,1));done=true;});
 auto end=std::chrono::steady_clock::now()+std::chrono::seconds(5);
 while(!s->entered){assert(std::chrono::steady_clock::now()<end);std::this_thread::yield();}
 assert(!captures&&!done&&label[0]==0xa5&&g_pending_colors.active);
 s->complete=true;cpu.join();assert(done&&s->waits==1&&!captures);
 pending_overlap=true;assert(TryPublishGen5ConstantReleaseLabel(address,37,1)&&captures==1);
 queue.Close();}
''')

    def test_disjoint_alias_boundary_and_old_gpu_only_pin_are_not_confused(self):
        self.execute(self.fixture()+r'''
int main(){setup();const auto address=uintptr_t(label.data());
 auto& maps=g_runtime.amm_guest_mappings;
 // The neighboring physical byte does not alias this four-byte host write.
 maps.push_back({address+8192,4096,0x20004,1,false,0x10});
 assert(view(address,4));assert(!view(address+1,4));maps.pop_back();
 maps.push_back({address+8192,4096,Ps5DirectMemorySize-1,1,false,0x10});
 assert(!view(address,4));maps.pop_back();
 maps[0].guest_protection=0;
 auto pin=g_ps5_gpu_only_amm_pins.Acquire(std::span<const AmmGuestMapping>{maps},
   address,4,42,Ps5DirectMemorySize);assert(pin);
 // A stale physical GPU pin cannot be waved away by a new CPU-visible record.
 maps[0].guest_protection=3;assert(!view(address,4));
 pin.reset();assert(view(address,4));
 assert(!g_ps5_gpu_only_amm_pins.Acquire(std::span<const AmmGuestMapping>{maps},
   address,4,42,Ps5DirectMemorySize)); // CPU query never grants GPU-only rights.
}
''')


if __name__=='__main__':unittest.main()
