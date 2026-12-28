"""Actual pending-depth carry, color publication, observers and teardown."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_early_draw_submission_adapter_execution as early
from tests import test_ps5_shared_sampled_pins_adapter_execution as shared
from tests import test_ps5_protected_output_integration_execution as protected

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'


class PendingDepthCarry(unittest.TestCase):
    execute = shared.SharedSampledPinsAdapter.execute

    def fixture(self):
        text = SOURCE.read_text()
        helper = early.EarlyDrawSubmissionAdapter()


        cpp = helper.fixture(text, final_release=True) + helper.setup().replace('c.address=1000;', 'c.address=0x10000;')



        cpp = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "gen5_private_output_mappings.h"\n' + cpp
        stats_start = text.index('    struct { std::uint64_t attempts{},groups{},colors{},depth_groups{}')
        stats_end = text.index('queued_output_stats;', stats_start) + len('queued_output_stats;')
        cpp = cpp.replace('struct Presenter {', 'struct Presenter {\n'
                          'bool queued_output_flow{},resident_attachment_flow{};\n'
                          + text[stats_start:stats_end], 1)
        declarations = r'''
std::array<Gen5PrivateOutputMappings::ProducerReceipt,8>g_pending_color_producers;
std::array<Gen5PrivateOutputMappings::ProducerReceipt,3>g_pending_depth_producers;
std::array<Gen5ProtectedOutputTicket,3>g_pending_depth_epoch_tickets;
bool g_pending_depth_epoch_reentered{};
std::array<std::atomic<uint64_t>,8>g_gen5_queued_commit_refusals;
Gen5DeferOutputResult TryQueueGen5PendingOutputs(Presenter&p,VulkanGen5ReadBytes,VulkanGen5WriteBytes,void*,bool=false){
 assert(!p.queued_output_flow);std::terminate(); // This suite cannot admit a queued path.
}
'''
        at = cpp.index('void DropGen5PendingColorsLocked(')
        cpp = cpp[:at] + declarations + cpp[at:]
        cpp += r'''
#include "gen5_pending_depth_carry.h"
void reset_carry(Presenter&p){
 setup(p);p.pending_retile_diagnostic=false;p.graphics_cpu_linear_upload_diagnostic=false;
 p.graphics_sampled_shared_pins_diagnostic=false;p.early_deferred_submit_diagnostic=true;
 dropped_images.clear();returned_images.clear();write_seen=fail_write_at=0;
 capture_oom=adopt_oom=arm_adopt_oom=pool_accept=false;targets_committed=true;
 auto&d=g_pending_colors.depth_image;d.image=H<VkImage>(103);d.memory=H<VkDeviceMemory>(104);
 d.view=H<VkImageView>(105);d.allocation_bytes=4096;
 g_pending_colors_active=true;
}
AgcDepthAttachment attachment(){
 AgcDepthAttachment d;d.active=true;d.width=640;d.height=360;d.depth_format=3;
 d.depth_address=2000;d.stencil_address=2500;d.htile_address=3000;d.depth_tile=d.stencil_tile=24;return d;
}
bool eligible(Presenter&p,const AgcDepthAttachment&d,bool enabled=true,bool deferred=true){
 return CanCarryGen5PendingDepth(g_pending_colors,p.device,d,640,360,enabled,deferred,
  [](auto w,auto h,auto t,auto b){return Gen5GuestImageStorageBytes(w,h,t,b);});
}
'''
        return cpp

    def test_full_storage_identity_dirty_stale_device_and_disabled_gates(self):
        self.execute(self.fixture() + r'''
int main(){for(unsigned mode=0;mode<25;++mode){Presenter p;reset_carry(p);auto d=attachment();
 auto&g=g_pending_colors;bool enabled=true,deferred=true;
 assert(eligible(p,d));
 if(mode==1)enabled=false;if(mode==2)deferred=false;if(mode==3)d.active=false;
 if(mode==4)g.active=false;if(mode==5)g.stale=true;if(mode==6)g.depth=false;
 if(mode==7)g.device=H<VkDevice>(99);if(mode==8)++g.width;if(mode==9)++g.height;
 if(mode==10)++d.width;if(mode==11)++d.height;if(mode==12)g.depth_image.image={};
 if(mode==13)g.depth_image.memory={};if(mode==14)g.depth_image.view={};
 if(mode==15)++d.htile_address;if(mode==16)++d.depth_address;if(mode==17)++d.stencil_address;
 if(mode==18)d.depth_format=1;if(mode==19)++d.depth_tile;if(mode==20)++d.stencil_tile;
 if(mode==21)g.depth_aspect=2;if(mode==22)--g.depth_guest_sizes[1];
 if(mode==23)--g.depth_linear_sizes[0];if(mode==24)g.depth_bytes[1]=4;
 assert(eligible(p,d,enabled,deferred)==(mode==0));
 }Presenter p;reset_carry(p);auto d=attachment();g_pending_colors.dirty=false;
 assert(eligible(p,d));g_pending_colors.mask=0;assert(eligible(p,d));
 // Pipeline write/test state is NOT storage identity; it is still applied by
 // the actual subsequent draw. Exact bytes/layout, not a signature hash, own it.
 d.depth_write=true;d.stencil_test=true;d.front.reference=33;assert(eligible(p,d));
}
''', preamble='')

    def test_actual_color_switch_keeps_depth_then_final_observer_publishes_exact_planes(self):
        self.execute(self.fixture() + r'''
int main(){for(bool timeline:{false,true})for(bool early_on:{false,true}){
 Presenter p;reset_carry(p);g_readback_batch_enabled=timeline;p.early_deferred_submit_diagnostic=early_on;
 enqueue(p,200);kick(p);expected_live_owners=1;const auto original=g_pending_colors;
 bool carried{};ReleaseGen5PendingColorsLocked(p,read,write,nullptr,true,&carried);
 assert(carried&&!inflight&&busy_ids.empty()&&!owners&&retired);
 auto&g=g_pending_colors;assert(g.active&&g.dirty&&!g.stale&&!g.mask&&!g.signature&&g.depth&&g_pending_colors_active);
 assert(g.depth_image.image==original.depth_image.image&&g.depth_image.memory==original.depth_image.memory);
 assert(g.depth_publish==original.depth_publish&&g.htile_word==original.htile_word&&g.device==p.device);
 assert(read_count==1&&write_count==1&&htile_count==0&&published_depth.empty()&&published_stencil.empty());
 assert(std::count(dropped_images.begin(),dropped_images.end(),103)==0);
 assert(eligible(p,attachment()));
 // A rejected next draw leaves this owner globally visible. The ordinary
 // final boundary still publishes all depth/stencil/HTILE and retires it once.
 ReleaseGen5PendingColorsLocked(p,read,write,nullptr);
 assert(!g.active&&!g_pending_colors_active&&!g.depth&&htile_count==1);
 auto expected=fresh_depth;assert(TransformGen5GuestImage(false,linear_depth,expected,24,640,360,4,true));
 assert(published_depth==expected);expected=fresh_stencil;
 assert(TransformGen5GuestImage(false,linear_stencil,expected,24,640,360,1,true)&&published_stencil==expected);
 assert(std::count(dropped_images.begin(),dropped_images.end(),103)==1&&!inflight);
}}
''', preamble='')

    def test_failed_color_publication_never_reports_carry_and_retires_before_destroy(self):
        self.execute(self.fixture() + r'''
int main(){for(unsigned scenario=0;scenario<4;++scenario){
 Presenter p;reset_carry(p);enqueue(p,200);kick(p);expected_live_owners=1;
 if(scenario==0)fail_write_at=1;
 if(scenario==1){injected_wait_result=VK_ERROR_OUT_OF_HOST_MEMORY;drain_results={VK_SUCCESS};}
 if(scenario==2){fail_submit_at=2;drain_results={VK_SUCCESS};}
 if(scenario==3)injected_wait_result=VK_ERROR_DEVICE_LOST;
 bool carried=true;ReleaseGen5PendingColorsLocked(p,read,write,nullptr,true,&carried);
 assert(!carried&&!inflight&&busy_ids.empty()&&!g_pending_colors.active&&!owners);
 assert(std::count(dropped_images.begin(),dropped_images.end(),103)==1);
}}
''', preamble='')

    def test_actual_memory_read_and_write_conflict_see_depth_only_pending_owner(self):
        text = SOURCE.read_text()
        cpp = self.fixture() + r'''
Presenter g_presenter;
struct Gen5PendingAwareMemory{VulkanGen5ReadBytes read{};VulkanGen5WriteBytes write{};void*context{};};
unsigned breaks{};void BreakVulkanGen5DrawRun(unsigned){++breaks;}
'''
        observers = text[text.index('bool Gen5PendingColorsOverlap(const std::uint64_t address, const std::size_t size) {'):]
        cpp += '\n'.join(support.block(observers, name) for name in (
            'bool Gen5PendingColorsOverlap(', 'bool Gen5PendingAwareRead(', 'bool Gen5PendingWriteConflict('))
        self.execute(cpp + r'''
int main(){auto&p=g_presenter;reset_carry(p);enqueue(p,200);kick(p);
 bool carried{};ReleaseGen5PendingColorsLocked(p,read,write,nullptr,true,&carried);assert(carried);
 const auto bytes=g_pending_colors.depth_guest_sizes[0];std::vector<uint8_t>out(bytes);
 Gen5PendingAwareMemory memory{read,write,nullptr};
 assert(Gen5PendingColorsOverlap(2000,bytes)&&Gen5PendingColorsOverlap(3000,8));
 assert(Gen5PendingAwareRead(&memory,2000,out.data(),out.size()));
 assert(breaks==1&&!g_pending_colors.dirty&&htile_count==1&&!published_depth.empty());
 // A later write still marks the old image stale, so eligibility is revoked
 // even though its VA/extent and Vulkan handles are unchanged.
 assert(Gen5PendingWriteConflict(memory,2500,1));assert(g_pending_colors.stale&&breaks==2);
 assert(!eligible(p,attachment()));ReleaseGen5PendingColorsLocked(p,read,write,nullptr);
 assert(!g_pending_colors.active&&std::count(dropped_images.begin(),dropped_images.end(),103)==1);
}
''', preamble='')

    def test_entire_ps4_translation_unit_unchanged_and_retry_preserves_depth_policy(self):


        baseline = ROOT.parent/'tlou-gold-vivo-20261006/native-candidates/sons-resident-buffer-flow-20261019/source-frozen/src/executor/ps5_desktop/vulkan_presenter.cpp'
        self.assertTrue(baseline.is_file())
        compiler, env, msvc = support.compiler_command()
        tokens = []
        with tempfile.TemporaryDirectory(prefix='lsx4-depth-carry-ps4-') as folder:
            cpp = Path(folder) / 'compare.cpp'
            for path in (baseline, SOURCE):
                source = re.sub(r'^\s*#include[^\n]*', '', path.read_text(), flags=re.M)
                cpp.write_text('#define __ANDROID__ 1\n' + source.replace('__LINE__', 'TEST_LINE'))
                result = subprocess.run(compiler + (['/EP', str(cpp)] if msvc else ['-E', '-P', str(cpp)]),
                    cwd=folder, env=env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                tokens.append(re.findall(r'\w+|[^\s]', result.stdout))
        self.assertEqual(tokens[0], tokens[1])
        source = SOURCE.read_text()
        self.assertIn('false, final_sources, publish_depth); // Bounded to ONE retry.', source)
        self.assertIn('pending_colors.mask == 0 && can_carry_depth()', source)
        self.assertIn('presenter.protected_output && !presenter.permanently_failed && !presenter.render_capture', source)
        self.assertIn('ResolveVulkanGen5CheckPrivateRange(submitted_read_bytes, submitted_write_bytes)', source)

    def test_actual_runtime_requires_nonaliased_private_owner_no_exposure_and_no_dma_snapshot(self):
        runtime = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        method = support.block(runtime, '    static bool CheckPrivateRange(')
        cpp = protected.ProtectedOutputIntegration().runtime_fixture().replace(
            ' static inline std::mutex copy_mutex_;', method + '\n static inline std::mutex copy_mutex_;')
        self.assertIn(method, cpp)
        self.execute(cpp + r'''
int main(){GpuGuestMemoryContext context;
 assert(!context.CheckPrivateRange(&context,A,8192));
 assert(g_ps5_output_mappings.AddNewPrivate(A,16384,7,4096));
 assert(context.CheckPrivateRange(&context,A,8192));
 assert(!context.CheckPrivateRange(nullptr,A,8192));assert(!context.CheckPrivateRange(&context,0,8192));
 assert(!context.CheckPrivateRange(&context,A,0));assert(!context.CheckPrivateRange(&context,UINT64_MAX-4,8192));
 assert(!context.CheckPrivateRange(&context,A,32768));
 g_ps5_outputs_admit=false;assert(!context.CheckPrivateRange(&context,A,8192));g_ps5_outputs_admit=true;
 g_ps5_outputs_started=false;assert(!context.CheckPrivateRange(&context,A,8192));g_ps5_outputs_started=true;
 g_runtime.mappings.value.protection=7;assert(!context.CheckPrivateRange(&context,A,8192));
 g_runtime.mappings.value.protection=1;assert(!context.CheckPrivateRange(&context,A,8192));
 g_runtime.mappings.value.protection=3;g_runtime.mappings.value.owner_token=8;
 assert(!context.CheckPrivateRange(&context,A,8192));g_runtime.mappings.value.owner_token=7;
 Snapshot snapshot;snapshot.ranges.push_back({A+4,std::vector<uint8_t>(1,0)});
 g_active_submit_resource_snapshot=&snapshot;assert(!context.CheckPrivateRange(&context,A,8192));
 g_active_submit_resource_snapshot=nullptr;assert(context.CheckPrivateRange(&context,A,8192));
 assert(g_ps5_output_mappings.Expose(A+4096,1));assert(!context.CheckPrivateRange(&context,A,8192));
 assert(context.CheckPrivateRange(&context,A,4096));
 assert(g_ps5_immutable_pages.calls==0); // Pure admission; no permission handoff/content publication.
}
''', preamble='')


if __name__ == '__main__': unittest.main()
