"""Execute the real sampled-input boundary and queued producer; no phone/FPS claim."""
import unittest

from tests import test_exact_snapshot_retry_execution as extract
from tests import test_ps5_queued_whole_flow_execution as whole


class SampledInputBoundary(unittest.TestCase):
    execute = whole.WholeQueuedFlow.execute

    def fixture(self):
        source = whole.cohort.SOURCE.read_text()
        cpp = whole.WholeQueuedFlow().fixture()
        gate = extract.block(cpp, 'Gen5DeferOutputResult gate(')
        start = gate.index(' if(gate_result==Gen5DeferOutputResult::Protected&&native_result==VK_SUCCESS){')
        end = gate.index(' gates_returned=true;', start)
        cpp = cpp.replace(gate, gate[:start] + gate[end:], 1)
        cpp += '\n' + extract.block(source, 'void ReleaseGen5PendingColorsLocked(') + '\n'
        cpp += r'''
struct Binding {
 uint64_t guest_address{}; unsigned type=9, depth=1, width=128, height=128, tile_mode{}, format{};
 bool read=true, written{}, atomic{}, depth_compare{};
 unsigned descriptor_dword_count=6;std::array<uint32_t,8>descriptor{};
};
struct Gen5ComputeProgramInfo {std::vector<Binding> images;};
struct Format {VkFormat vulkan=VK_FORMAT_R8G8B8A8_UNORM;unsigned element_bytes=4,block_width=1,block_height=1;};
Format GetGen5GuestFormat(unsigned id,bool force){assert(!force);Format f;
 if(id==1)f.vulkan=VK_FORMAT_UNDEFINED;if(id==2)f.block_width=4;return f;}
bool AgcDepthRangesOverlap(uint64_t a,size_t n,uint64_t b,size_t m){
 return n&&m&&a<b+m&&b<a+n;}
'''
        cpp += extract.block(source, 'bool SealGen5SampledInputProducer(') + '\n'
        return cpp

    def test_actual_producer_is_sealed_before_gpu_sample_without_canonical_download(self):
        self.execute(self.fixture() + r'''
int main(){
 Presenter p;Gen5PrivateOutputMappings maps;initialize(p,maps);p.resident_attachment_flow=true;
 p.graphics_cpu_linear_upload_diagnostic=p.graphics_sampled_shared_pins_diagnostic=true;
 const auto old=g_pending_colors.slots[0];const auto key=old.sampled_creation;
 Gen5ComputeProgramInfo program;Binding b;b.guest_address=old.address;program.images.push_back(b);
 enqueue(p,200);enqueue(p,201);
 assert(SealGen5SampledInputProducer(p,program,true,read,write,nullptr));
 assert(commits==1&&native_submits==1&&!downloads&&inflight&&!retired);
 assert(!g_pending_colors.active&&p.queued_output_stats.colors==8);
 Gen5RetainedImageKey sampled;
 assert(TryMakeGen5PublishedSampledShapeKey({old.address,128,128,old.tile,old.element_bytes,
  key.image.format,old.guest_size,old.linear_size},sampled));
 auto pin=p.queued_sampled_images.Find(sampled,key.generation,[](const auto&){return true;});
 assert(pin&&pin->ResourceValue().image==old.image&&!downloads);
 // The next draw holds the original immutable image, not a mutable attachment.
 assert(RetireQueuedGen5BeforeBoundary(p)&&!inflight&&!downloads);
 for(auto& weak:p.queued_independent_readbacks)if(auto s=weak.lock()){
  (void)s->FreezeForDeviceClose();assert(s->NativeObjectsClosed());}
 pin.reset();held_sources.clear();p.queued_sampled_images.ClearLookup();p.queued_depth_images.ClearLookup();
 p.resident_depth.Clear();expected_producer.reset();assert(!owners);
}
''')

    def test_default_unsupported_and_disjoint_inputs_do_not_change_the_pending_owner(self):
        self.execute(self.fixture() + r'''
int main(){for(unsigned scenario=0;scenario<16;++scenario){
 Presenter p;Gen5PrivateOutputMappings maps;initialize(p,maps);p.resident_attachment_flow=true;
 p.graphics_cpu_linear_upload_diagnostic=p.graphics_sampled_shared_pins_diagnostic=true;
 const auto before=g_pending_colors;Gen5ComputeProgramInfo program;Binding b;
 b.guest_address=before.slots[0].address;bool native=true;
 switch(scenario){
 case 0:native=false;break;case 1:p.resident_attachment_flow=false;break;
 case 2:p.queued_output_flow=false;break;case 3:p.graphics_cpu_linear_upload_diagnostic=false;break;
 case 4:p.graphics_sampled_shared_pins_diagnostic=false;break;case 5:p.render_capture=true;break;
 case 6:b.read=false;break;case 7:b.written=true;break;case 8:b.atomic=true;break;
 case 9:b.depth_compare=true;break;case 10:b.type=10;break;case 11:b.depth=2;break;
 case 12:b.format=1;break;case 13:b.format=2;break;case 14:b.descriptor[5]=0x10;break;
 case 15:b.guest_address+=UINT64_C(0x10000000);break;
 }
 program.images.push_back(b);assert(SealGen5SampledInputProducer(p,program,native,read,write,nullptr));
 assert(!commits&&!native_submits&&!downloads&&g_pending_colors.active);
 assert(g_pending_colors.slots[0].image==before.slots[0].image&&g_pending_colors.mask==before.mask);
 p.render_capture=false;p.queued_output_flow=true;DropGen5PendingColorsLocked(p);
 expected_producer.reset();g_pending_colors={};g_pending_color_producers={};g_pending_depth_producers={};
}}
''')

    def test_gpu_gate_failure_is_fatal_not_a_fake_sample_or_cpu_fallback(self):
        self.execute(self.fixture() + r'''
int main(){
 Presenter p;Gen5PrivateOutputMappings maps;initialize(p,maps);p.resident_attachment_flow=true;
 p.graphics_cpu_linear_upload_diagnostic=p.graphics_sampled_shared_pins_diagnostic=true;
 Gen5ComputeProgramInfo program;Binding b;b.guest_address=g_pending_colors.slots[0].address;program.images.push_back(b);
 enqueue(p,200);gate_result=Gen5DeferOutputResult::Fatal;
 assert(!SealGen5SampledInputProducer(p,program,true,read,write,nullptr));
 assert(p.permanently_failed&&commits==1&&!native_submits&&!downloads);
 for(auto& weak:p.queued_independent_readbacks)if(auto s=weak.lock()){
  (void)s->FreezeForDeviceClose();assert(s->NativeObjectsClosed());}
 held_sources.clear();p.queued_sampled_images.ClearLookup();p.queued_depth_images.ClearLookup();
 DropGen5PendingColorsLocked(p);expected_producer.reset();assert(!owners&&!inflight);
}
''')

    def test_full_graphics_entry_seals_before_adoption_and_cpu_readers(self):
        text = whole.cohort.SOURCE.read_text()
        entry = extract.block(text, 'bool ExecuteVulkanGen5Graphics(')
        call = entry.index('SealGen5SampledInputProducer(')
        self.assertLess(call, entry.index('const auto can_carry_depth ='))
        self.assertLess(call, entry.index('bool adopt_colors='))
        self.assertLess(call, entry.index('read_bytes = &Gen5PendingAwareRead;'))

        reader = extract.block(text, 'bool Gen5PendingAwareRead(void* const context,')
        self.assertIn('PublishGen5PendingColorsLocked(', reader)
        self.assertIn('return memory.read(memory.context, address, out, size);', reader)


if __name__ == '__main__':
    unittest.main()
