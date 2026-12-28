"""Actual presenter transaction + private mapping store + native GPU fences."""
from pathlib import Path
import unittest
from tests import test_ps5_constant_release_labels_execution as labels
from tests import test_ps5_native_submission_batch_execution as native
from tests import test_exact_snapshot_retry_execution as extract

ROOT=Path(__file__).resolve().parents[1]


class DisjointPacketWrite(unittest.TestCase):
    def execute(self,body):native.NativeSubmissionBatch.execute(self,body,'')

    def fixture(self):
        runtime=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        renderer=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        cpp=labels.ConstantReleaseLabels().fixture()
        needle='struct {std::mutex mutex;}g_runtime;'
        assert cpp.count(needle)==1
        cpp=cpp.replace(needle,r'''
bool private_mapping=true,owns_mapping=true,snapshot_overlap=false,outputs_failed=false;
std::atomic<bool>g_ps5_outputs_started{true};bool g_ps5_outputs_admit=true;
struct Mapping {unsigned protection=3;uint64_t owner_token=42;}mapping;
struct {std::mutex mutex;struct {Mapping*Find(uint64_t address,size_t bytes,unsigned access){
 assert(access==3);return address>=uintptr_t(label.data())&&bytes<=label.size()&&
 address<=uintptr_t(label.data())+label.size()-bytes?&mapping:nullptr;}}mappings;}g_runtime;
struct {bool Find(uint64_t,size_t,uint64_t owner){assert(owner==42);return private_mapping;}}g_ps5_output_mappings;
bool ProtectedOutputSnapshotOverlap(uint64_t,size_t){return snapshot_overlap;}
''')
        needle='struct Outputs {bool overlap{};unsigned observed{};'
        assert cpp.count(needle)==1
        cpp=cpp.replace(needle,needle+'\n bool Failed(){return outputs_failed;}')
        needle='struct GpuGuestMemoryContext {static bool Read(){return true;}static bool Write(){return true;}};'
        assert cpp.count(needle)==1
        cpp=cpp.replace(needle,'class GpuGuestMemoryContext {public:\n'
            'inline static std::mutex copy_mutex_;\n'
            'static bool Read(){return true;}static bool Write(){return true;}\n'
            'bool Owns(const Mapping*p){return p&&owns_mapping;}\n'+
            extract.block(runtime,'    static bool StorePrivateCommandPacket(')+'\n};\n'
            'bool TryPublishGen5PrivatePacketRange(GpuGuestMemoryContext&,uint64_t,const void*,size_t,size_t,bool);')
        cpp+=r'''
std::mutex g_mutex;
struct {bool reference_combat_flow=true,queued_output_flow=true,resident_attachment_flow=true;
 bool permanently_failed{},render_capture{};struct {bool vertex{},pixel{};}gpu_validation_scope;}g_presenter;
struct {bool active=true,stale{};}g_pending_colors;
bool pending_overlap{};unsigned range_callbacks{};
bool Gen5PendingColorsOverlap(uint64_t,size_t){return pending_overlap;}
namespace Lsx4::Ps5Desktop {
'''+extract.block(renderer,'bool TryVulkanGen5DisjointHostWrite(')+'\n}\n'
        cpp+=extract.block(runtime,'bool TryPublishGen5PrivatePacketRange(')
        cpp+=extract.block(runtime,'bool TryPublishGen5ImmediateDataWrite(')
        return '#define LSX4_PS5_REFERENCE_DISJOINT_CP_WRITES 1\n'+cpp

    def test_disjoint_private_labels_and_data_do_not_capture_or_close_the_pending_gpu_pass(self):
        self.execute(self.fixture()+r'''
int main(){auto s=std::make_shared<State>();s->complete=false;std::mutex mutex;
 Queue queue(std::chrono::milliseconds(1000));auto a=prepare(s,mutex);captured_owner=a.resolution.Producer();
 const std::array commands{handle<VkCommandBuffer>(11)};assert(queue.Enqueue(a.native,a.resolution,commands));
 assert(TryPublishGen5ConstantReleaseLabel(uintptr_t(label.data()),0x1122334455667788ull,2));
 const std::array<uint32_t,2>values{17,29};assert(TryPublishGen5ImmediateDataWrite(uintptr_t(label.data()+8),values,true));
 assert(!captures&&!s->submits&&!s->waits&&g_pending_colors.active&&!g_pending_colors.stale);
 assert(writes_observed==3&&std::memcmp(label.data()+8,values.data(),8)==0);
 assert(captured_owner->CurrentStatus()==Producer::Status::Scheduled&&!captured_owner->CanReleaseResources());
 s->complete=true;assert(captured_owner->AwaitRetirement());queue.Close();}
''')

    def test_pending_attachment_overlap_keeps_original_capture_and_actual_fence_wait(self):
        self.execute(self.fixture()+r'''
int main(){auto s=std::make_shared<State>();s->complete=false;std::mutex mutex;
 Queue queue(std::chrono::milliseconds(1000));auto a=prepare(s,mutex);captured_owner=a.resolution.Producer();
 const std::array commands{handle<VkCommandBuffer>(11)};assert(queue.Enqueue(a.native,a.resolution,commands));
 pending_overlap=true;g_ps5_gpu_outputs.overlap=true;label.fill(0xa5);std::atomic<bool>done{};
 std::thread cpu([&]{assert(TryPublishGen5ConstantReleaseLabel(uintptr_t(label.data()),17,1));done=true;});
 auto end=std::chrono::steady_clock::now()+std::chrono::seconds(5);
 while(!s->entered){assert(std::chrono::steady_clock::now()<end);std::this_thread::yield();}
 assert(captures==1&&!done&&label[0]==0xa5&&!writes_observed);
 s->complete=true;cpu.join();assert(done&&s->waits==1);queue.Close();}
''')

    def test_shared_or_escaped_mapping_never_uses_private_no_capture_route(self):
        self.execute(self.fixture()+r'''
int main(){label.fill(0xa5);const auto before=label;uint32_t value=7;GpuGuestMemoryContext context;
 auto write=[&]{return GpuGuestMemoryContext::StorePrivateCommandPacket(&context,uintptr_t(label.data()),&value,4,0,false);};
 private_mapping=false;assert(!write()&&label==before);private_mapping=true;
 owns_mapping=false;assert(!write()&&label==before);owns_mapping=true;
 snapshot_overlap=true;assert(!write()&&label==before);snapshot_overlap=false;
 mapping.protection=1;assert(!write()&&label==before);mapping.protection=3;
 private_mapping=false;assert(TryPublishGen5ConstantReleaseLabel(uintptr_t(label.data()),7,1)&&captures==1);
}
''')

    def test_previous_registered_output_waits_without_closing_disjoint_pending_pass(self):
        self.execute(self.fixture()+r'''
int main(){auto s=std::make_shared<State>();s->complete=false;std::mutex mutex;
 Queue queue(std::chrono::milliseconds(1000));auto a=prepare(s,mutex);captured_owner=a.resolution.Producer();
 const std::array commands{handle<VkCommandBuffer>(11)};assert(queue.Enqueue(a.native,a.resolution,commands));
 g_ps5_gpu_outputs.overlap=true;label.fill(0xa5);std::atomic<bool>done{};
 std::thread cpu([&]{assert(TryPublishGen5ConstantReleaseLabel(uintptr_t(label.data()),31,1));done=true;});
 auto end=std::chrono::steady_clock::now()+std::chrono::seconds(5);
 while(!s->entered){assert(std::chrono::steady_clock::now()<end);std::this_thread::yield();}
 assert(!captures&&!done&&label[0]==0xa5&&g_pending_colors.active);
 s->complete=true;cpu.join();assert(done&&s->waits==1&&!captures&&g_pending_colors.active);queue.Close();}
''')

    def test_presenter_refusals_never_invoke_the_store_callback(self):
        self.execute(self.fixture()+r'''
bool callback(void*){++range_callbacks;return true;}
int main(){int context{};const auto address=uintptr_t(label.data());
 auto write=[&]{return TryVulkanGen5DisjointHostWrite(address,4,callback,&context);};
 g_presenter.reference_combat_flow=false;assert(!write());g_presenter.reference_combat_flow=true;
 g_presenter.render_capture=true;assert(!write());g_presenter.render_capture=false;
 g_presenter.gpu_validation_scope.vertex=true;assert(!write());g_presenter.gpu_validation_scope.vertex=false;
 g_pending_colors.stale=true;assert(!write());g_pending_colors.stale=false;
 pending_overlap=true;assert(!write());pending_overlap=false;
 assert(!TryVulkanGen5DisjointHostWrite(UINT64_MAX-1,4,callback,&context));
 assert(!range_callbacks);assert(write()&&range_callbacks==1);}
''')
