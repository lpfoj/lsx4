"""Synchronous CP writes do not grant GPU residency to CPU-exposed bytes."""
import unittest
from tests import test_ps5_disjoint_packet_write_execution as packets
from tests import test_ps5_sparse_host_exposure_execution as mappings


class PrivateCpHostWrite(unittest.TestCase):
    execute = packets.DisjointPacketWrite.execute

    def fixture(self):
        cpp = packets.DisjointPacketWrite().fixture()
        cpp = cpp.replace('alignas(16) std::array<unsigned char,32>label;',
                          'alignas(4096) std::array<unsigned char,4096>label;')
        original = ('struct {bool Find(uint64_t,size_t,uint64_t owner){assert(owner==42);'
                    'return private_mapping;}}g_ps5_output_mappings;')
        assert cpp.count(original) == 1
        cpp = cpp.replace(original, '#include "gen5_private_output_mappings.h"\n'
                          'Lsx4::Ps5Desktop::Gen5PrivateOutputMappings g_ps5_output_mappings;')
        return '#define LSX4_PS5_PRIVATE_CP_HOST_WRITES 1\n' + cpp

    def test_cpu_exposed_label_keeps_pass_open_but_remains_ineligible_for_gpu(self):
        self.execute(self.fixture() + r'''
int main(){auto address=uintptr_t(label.data());
 assert(g_ps5_output_mappings.AddNewPrivate(address,label.size(),42,4096));
 assert(g_ps5_output_mappings.Expose(address,16));
 assert(!g_ps5_output_mappings.Find(address,4,42));
 assert(!g_ps5_output_mappings.CaptureProducer(address,4096,42,4096));
 auto s=std::make_shared<State>();s->complete=false;std::mutex mutex;
 Queue queue(std::chrono::milliseconds(1000));auto a=prepare(s,mutex);captured_owner=a.resolution.Producer();
 const std::array commands{handle<VkCommandBuffer>(11)};assert(queue.Enqueue(a.native,a.resolution,commands));
 assert(TryPublishGen5ConstantReleaseLabel(address,0x1122334455667788ull,2));
 const std::array<uint32_t,2>values{17,29};assert(TryPublishGen5ImmediateDataWrite(address+8,values,true));
 assert(!captures&&!s->submits&&!s->waits&&g_pending_colors.active);
 assert(writes_observed==3&&std::memcmp(label.data()+8,values.data(),8)==0);
 assert(!g_ps5_output_mappings.Find(address,4,42));
 assert(captured_owner->CurrentStatus()==Producer::Status::Scheduled&&!captured_owner->CanReleaseResources());
 s->complete=true;assert(captured_owner->AwaitRetirement());queue.Close();}
''')

    def test_exposed_label_overlapping_real_gpu_output_still_waits_for_actual_fence(self):
        self.execute(self.fixture() + r'''
int main(){auto address=uintptr_t(label.data());
 assert(g_ps5_output_mappings.AddNewPrivate(address,label.size(),42,4096));
 assert(g_ps5_output_mappings.Expose(address,16));
 auto s=std::make_shared<State>();s->complete=false;std::mutex mutex;
 Queue queue(std::chrono::milliseconds(1000));auto a=prepare(s,mutex);captured_owner=a.resolution.Producer();
 const std::array commands{handle<VkCommandBuffer>(11)};assert(queue.Enqueue(a.native,a.resolution,commands));
 g_ps5_gpu_outputs.overlap=true;label.fill(0xa5);std::atomic<bool>done{};
 std::thread cpu([&]{assert(TryPublishGen5ConstantReleaseLabel(address,31,1));done=true;});
 auto end=std::chrono::steady_clock::now()+std::chrono::seconds(5);
 while(!s->entered){assert(std::chrono::steady_clock::now()<end);std::this_thread::yield();}
 assert(!captures&&!done&&label[0]==0xa5&&g_pending_colors.active);
 s->complete=true;cpu.join();assert(done&&s->waits==1&&!captures);queue.Close();}
''')

    def test_identity_bounds_exclusion_and_unmap_are_not_relaxed(self):
        fixture = '#define LSX4_PS5_PRIVATE_CP_HOST_WRITES 1\n' + mappings.SparseHostExposure().fixture()
        mappings.SparseHostExposure.execute(self, fixture + r'''
int main(){M m;select(m);assert(m.AddNewPrivate(A,N,7,4096));
 assert(m.Expose(A+64,8));assert(!m.Find(A+64,8,7));
 assert(m.HasPrivateBackingForCommandWrite(A+64,8,7));
 assert(!m.HasPrivateBackingForCommandWrite(A+64,8,8));
 assert(!m.HasPrivateBackingForCommandWrite(A-1,8,7));
 assert(!m.HasPrivateBackingForCommandWrite(A+N-4,8,7));
 assert(!m.HasPrivateBackingForCommandWrite(A,65537,7));
 assert(!m.HasPrivateBackingForCommandWrite(UINT64_MAX-3,8,7));
 assert(!m.HasPrivateBackingForCommandWrite(A,0,7));
 assert(m.Exclude(A,1));assert(!m.HasPrivateBackingForCommandWrite(A+64,8,7));
 m.Erase(A,1);assert(!m.HasPrivateBackingForCommandWrite(A+64,8,7));
 assert(m.AddNewPrivate(A,N,8,4096));assert(!m.HasPrivateBackingForCommandWrite(A+64,8,7));
 assert(m.HasPrivateBackingForCommandWrite(A+64,8,8));
 m.ExcludeAll();assert(!m.HasPrivateBackingForCommandWrite(A+64,8,8));}
''')


if __name__ == '__main__':
    unittest.main()
