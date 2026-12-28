"""Production admission predicate plus actual queued-fence ordering."""
from pathlib import Path
import unittest
from tests import test_ps5_native_submission_batch_execution as native
from tests import test_exact_snapshot_retry_execution as extract
ROOT=Path(__file__).resolve().parents[1]

class DisjointComputeBoundary(unittest.TestCase):
    def execute(self,body):native.NativeSubmissionBatch.execute(self,body,'')
    def fixture(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        signature='bool PreserveGen5CleanDisjointComputeLocked('

        definition=source.index(signature,source.index('void FlushVulkanGen5DeferredColorsQueuedBoundary(')+1)
        function=extract.block(source[definition:],signature)
        return native.PREAMBLE+r'''
#include <cstdarg>
constexpr int ANDROID_LOG_INFO=1;int __android_log_print(int,const char*,const char*,...){return 0;}
struct Buffer {uint64_t guest_address=0x10000,byte_count=4096;bool atomic{};};
struct Descriptor {unsigned kind{};};
struct Gen5ComputeProgramInfo {std::vector<Buffer>buffers;std::vector<int>images,samplers,addresses;
 std::vector<Descriptor>descriptors;};
using VulkanGen5ReadBytes=bool(*)(void*,uint64_t,void*,size_t);
using VulkanGen5WriteBytes=bool(*)(void*,uint64_t,const void*,size_t);
bool read(void*,uint64_t,void*,size_t){return true;}bool write(void*,uint64_t,const void*,size_t){return true;}
bool private_owner=true,overlap=false,alias_checked=false;
bool check(void*,uint64_t at,size_t size){alias_checked=true;return private_owner&&at&&size;}
auto ResolveVulkanGen5CheckPrivateRange(VulkanGen5ReadBytes,VulkanGen5WriteBytes){return check;}
bool Gen5PendingColorsOverlap(uint64_t,size_t){return overlap;}
struct {bool reference_combat_flow=true,resident_attachment_flow=true,queued_output_flow=true,
 resident_buffer_flow=true,permanently_failed{},render_capture{};unsigned device=1;
 struct{bool vertex{},pixel{};}gpu_validation_scope;std::vector<int>deferred_draws;
 size_t deferred_draw_bytes{},tile_wrapper_count{};
 struct {bool prefix{},attempt{},final{},unknown{};
 bool AcceptedPrefix()const{return prefix;}bool PrefixAttempted()const{return attempt;}
 bool FinalAttempted()const{return final;}bool UnknownSubmission()const{return unknown;}}early_draw_submission;
}g_presenter;
bool g_gen5_native_batch=true;
struct{bool active=true,dirty{},stale{};unsigned device=1;}g_pending_colors;
'''+function+r'''
bool preserves(Gen5ComputeProgramInfo& p){unsigned context=1;return PreserveGen5CleanDisjointComputeLocked(p,read,write,&context);}
'''

    def test_original_private_alias_admission_is_required_for_every_buffer(self):
        self.execute(self.fixture()+r'''
int main(){Gen5ComputeProgramInfo p;p.buffers.resize(2);assert(preserves(p)&&alias_checked);
 private_owner=false;assert(!preserves(p));private_owner=true;overlap=true;assert(!preserves(p));
 overlap=false;p.buffers[1].guest_address=UINT64_MAX-3;p.buffers[1].byte_count=8;assert(!preserves(p));
 p.buffers[1]={};p.buffers[1].atomic=true;assert(!preserves(p));}
''')

    def test_dirty_stale_unowned_or_unsubmitted_graphics_keeps_original_boundary(self):
        self.execute(self.fixture()+r'''
int main(){Gen5ComputeProgramInfo p;p.buffers.resize(1);assert(preserves(p));
 g_pending_colors.dirty=true;assert(!preserves(p));g_pending_colors.dirty=false;
 g_pending_colors.stale=true;assert(!preserves(p));g_pending_colors.stale=false;
 g_pending_colors.device=2;assert(!preserves(p));g_pending_colors.device=1;
 g_presenter.deferred_draws.push_back(1);assert(!preserves(p));g_presenter.deferred_draws.clear();
 g_presenter.deferred_draw_bytes=1;assert(!preserves(p));g_presenter.deferred_draw_bytes=0;
 g_presenter.tile_wrapper_count=1;assert(!preserves(p));g_presenter.tile_wrapper_count=0;
 g_presenter.early_draw_submission.prefix=true;assert(!preserves(p));}
''')

    def test_nonbuffer_resources_and_shared_gds_never_take_the_disjoint_route(self):
        self.execute(self.fixture()+r'''
int main(){Gen5ComputeProgramInfo p;p.buffers.resize(1);p.descriptors={{0},{16},{17}};assert(preserves(p));
 p.descriptors.push_back({14});assert(!preserves(p));p.descriptors.pop_back();
 p.images.push_back(1);assert(!preserves(p));p.images.clear();p.addresses.push_back(1);assert(!preserves(p));
 p.addresses.clear();p.samplers.push_back(1);assert(!preserves(p));}
''')

    def test_no_current_attachment_keeps_previous_queued_gpu_owners_without_global_retirement(self):
        self.execute(self.fixture()+r'''
int main(){Gen5ComputeProgramInfo p;p.buffers.resize(1);g_pending_colors.active=false;
 // Inactive slots may contain old metadata; they are not active attachments.
 g_pending_colors.stale=true;g_pending_colors.dirty=true;g_pending_colors.device=2;
 assert(preserves(p));private_owner=false;assert(!preserves(p));private_owner=true;
 g_presenter.deferred_draws.push_back(1);assert(!preserves(p));}
''')

    def test_exact_existing_opt_in_validation_and_device_failure_stay_fail_closed(self):
        self.execute(self.fixture()+r'''
int main(){Gen5ComputeProgramInfo p;p.buffers.resize(1);assert(preserves(p));
 g_presenter.reference_combat_flow=false;assert(!preserves(p));g_presenter.reference_combat_flow=true;
 g_presenter.permanently_failed=true;assert(!preserves(p));g_presenter.permanently_failed=false;
 g_presenter.render_capture=true;assert(!preserves(p));g_presenter.render_capture=false;
 g_presenter.gpu_validation_scope.pixel=true;assert(!preserves(p));g_presenter.gpu_validation_scope.pixel=false;
 g_gen5_native_batch=false;assert(!preserves(p));}
''')

    def test_disjoint_admission_does_not_submit_retire_or_signal_a_real_queued_producer(self):
        self.execute(self.fixture()+r'''
int main(){auto s=std::make_shared<State>();s->complete=false;std::mutex mutex;
 Queue queue(std::chrono::milliseconds(1000));auto graphics=prepare(s,mutex);
 auto producer=graphics.resolution.Producer();const std::array commands{handle<VkCommandBuffer>(11)};
 assert(queue.Enqueue(graphics.native,graphics.resolution,commands));
 Gen5ComputeProgramInfo p;p.buffers.resize(1);assert(preserves(p));
 assert(!s->submits&&!s->waits&&!producer->CanReleaseResources());
 // Same-queue compute admission flushes earlier recorded graphics, as the
 // real presenter's Gen5QueueCall does. It does NOT wait for that graphics.
 queue.Flush();assert(s->submits==1&&!s->waits&&!producer->CanReleaseResources());
 auto compute=prepare(s,mutex);auto compute_producer=compute.resolution.Producer();
 const std::array dispatch{handle<VkCommandBuffer>(12)};
 assert(compute.native->Submit(compute.resolution,dispatch)==VK_SUCCESS);
 assert(s->commands==std::vector<VkCommandBuffer>({commands[0],dispatch[0]})&&!s->waits);
 assert(!compute_producer->CanReleaseResources());s->complete=true;
 assert(producer->AwaitRetirement()&&compute_producer->AwaitRetirement());queue.Close();}
''')

if __name__=='__main__':unittest.main()
