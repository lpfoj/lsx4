"""Execute actual entry selection BEFORE candidate and queued producer.

Explicit runtime/native seams from the existing ownership suite. This is not
device performance proof. The 4d77 control shows why Queue-only tests missed an
unreachable route when the legacy independent-compute marker was OFF.
"""
from pathlib import Path
import unittest
from tests import test_ps5_resident_buffer_wiring_execution as wiring
from tests import test_exact_snapshot_retry_execution as extract

SOURCE = wiring.whole.cohort.SOURCE
OLD = Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-codex-aaa-builds-20261014\sons-depth-only-flow-20261020\source-frozen/src/executor/ps5_desktop/vulkan_presenter.cpp')

class ResidentComputeEntry(unittest.TestCase):
    execute = wiring.ResidentBufferWiring.execute

    def entry(self, text, name):
        function = text[text.index('bool ExecuteVulkanGen5ComputeBuffers('):]
        start = function.index('    auto read_bytes = submitted_read_bytes;')
        end = function.index('    if (spirv.empty()', start)
        return r'''
struct EntryResult {bool requested{},independent{};};
EntryResult '''+name+r'''(bool native_ps5_layout,bool success=true){
 auto submitted_read_bytes=read;auto submitted_write_bytes=write;void*submitted_memory_context=nullptr;
'''+function[start:end]+r'''
 fallback_publication.completed=success;
 return {resident_buffer_requested,independent_compute};
}
'''

    def controls(self, cpp):


        return cpp+r'''
std::array<std::atomic<uint64_t>,8>g_resident_buffer_flow_coverage;
std::atomic<bool>g_resident_buffer_selected;
bool legacy_enabled{};unsigned legacy_queries{},old_flushes{},queued_flushes{},run_breaks{};
bool Ps5IndependentComputeDiagnosticEnabled(){++legacy_queries;return legacy_enabled;}
void BreakVulkanGen5DrawRun(unsigned){++run_breaks;}
void FlushVulkanGen5DeferredColors(VulkanGen5ReadBytes,VulkanGen5WriteBytes,void*){++old_flushes;}
void FlushVulkanGen5DeferredColorsQueuedBoundary(VulkanGen5ReadBytes,VulkanGen5WriteBytes,void*){++queued_flushes;}
void reset_entry(bool selected,bool legacy){g_resident_buffer_selected=selected;legacy_enabled=legacy;
 legacy_queries=old_flushes=queued_flushes=run_breaks=0;}
'''+extract.block(SOURCE.read_text(),'struct Gen5ComputeFallbackPublication {')+';\n'

    def test_actual_entry_bypasses_unrelated_old_marker_only_when_strict_resident_selected(self):
        cpp = self.controls(wiring.ResidentBufferWiring().fixture())
        old_entry = self.entry(OLD.read_text(),'old_entry').replace('struct EntryResult {bool requested{},independent{};};','')
        cpp += self.entry(SOURCE.read_text(),'entry')+old_entry+r'''
int main(){
 reset_entry(true,false);auto old=old_entry(true);
 assert(!old.requested&&!old.independent&&old_flushes==1&&!queued_flushes); // Reproduced 4d77.
 reset_entry(true,false);auto current=entry(true);
 assert(current.requested&&current.independent&&!old_flushes&&queued_flushes==1&&!legacy_queries);
 reset_entry(false,false);current=entry(true);
 assert(!current.requested&&!current.independent&&old_flushes==1&&!queued_flushes);
 reset_entry(false,true);current=entry(true);
 assert(!current.requested&&current.independent&&!old_flushes&&!queued_flushes&&legacy_queries==1);
 reset_entry(true,true);current=entry(false);
 assert(!current.requested&&!current.independent&&old_flushes==1&&!queued_flushes&&!legacy_queries);
 reset_entry(true,false);current=entry(true,false);
 assert(current.requested&&queued_flushes==1&&old_flushes==1&&run_breaks==1); // Original CPU fallback.
}
'''
        self.execute(cpp)

    def test_actual_entry_then_original_shape_policy_then_native_owner_and_cpu_observer(self):
        text=SOURCE.read_text()
        cpp=wiring.ResidentBufferWiring().fixture()
        cpp=cpp.replace('std::vector<Buffer>buffers;',
                        'std::vector<Buffer>buffers;struct Descriptor{unsigned kind{};};std::vector<Descriptor>descriptors;',1)
        cpp=self.controls(cpp)+self.entry(text,'entry')
        start=text.index('    bool resident_compute_candidate=')
        end=text.index('    std::vector<Gen5PrivateOutputMappings::ProducerReceipt>',start)
        cpp+=r'''
bool candidate(Presenter&presenter,const Gen5ComputeProgramInfo&program,bool resident_buffer_requested){
'''+text[start:end]+r'''
 return resident_compute_candidate;
}
int main(){for(unsigned scenario=0;scenario<4;++scenario){Presenter p;Gen5PrivateOutputMappings maps;
 Gen5ComputeProgramInfo program;std::vector<HostBuffer>buffers;
 std::vector<Gen5PrivateOutputMappings::ProducerReceipt>receipts;
 std::array<std::array<uint8_t,4096>,3>data;start(p,maps,program,buffers,receipts,data);
 p.render_capture=false;reset_entry(true,false);auto selected=entry(true);
 assert(selected.requested&&!old_flushes&&queued_flushes==1&&candidate(p,program,selected.requested));
 early_observer=scenario==0;gate_result=scenario==1?Gen5DeferOutputResult::Fallback:Gen5DeferOutputResult::Protected;
 native_result=VK_SUCCESS;
 if(scenario==2){program.buffers[0].atomic=true;assert(!candidate(p,program,selected.requested));continue;}
 if(scenario==3){program.buffers[1].guest_address=program.buffers[0].guest_address;
  assert(!candidate(p,program,selected.requested));continue;}
 VkCommandBuffer command=H<VkCommandBuffer>(19);VkDescriptorPool pool=H<VkDescriptorPool>(31);
 std::vector<Gen5ResidentBuffers::Pin>inputs;
 const auto result=QueueGen5ResidentComputeBuffers(p,program,std::span<HostBuffer>(buffers),receipts,inputs,
  read,write,&maps,command,pool);
 if(observer.joinable())observer.join();
 if(scenario==0){assert(result==Gen5DeferOutputResult::Protected&&observer_done&&p.resident_buffer_dispatches==1);
  auto pin=p.resident_buffers.Find(0x10100,512,1,VK_BUFFER_USAGE_STORAGE_BUFFER_BIT,16,[](auto){return true;});
  assert(pin&&pin->KeyValue().address==0x10000&&pin->ResourceValue().buffer==H<VkBuffer>(100));
  assert(RetireQueuedGen5BeforeBoundary(p));
 }else{assert(result==Gen5DeferOutputResult::Fallback&&!native_submits&&command&&pool&&buffers[0].buffer);}
 for(auto&weak:p.resident_buffer_sources)if(auto source=weak.lock())(void)source->FreezeForDeviceClose();
 held_sources.clear();p.resident_buffers.ClearLookup();expected_producer.reset();assert(!inflight&&!owners);
}}
'''
        self.execute(cpp)

if __name__=='__main__':
    unittest.main()
