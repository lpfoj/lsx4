"""Execute the actual compute-owner/gate/native/cohort handoff, not header-only coverage."""
import unittest
from tests import test_ps5_queued_whole_flow_execution as whole
from tests import test_exact_snapshot_retry_execution as extract


class ResidentBufferWiring(unittest.TestCase):
    execute = whole.WholeQueuedFlow.execute

    def fixture(self):
        text=whole.cohort.SOURCE.read_text()
        cpp=whole.WholeQueuedFlow().fixture()
        cpp+=r'''
struct Gen5ComputeProgramInfo {
 struct Buffer {uint64_t guest_address{},byte_count{};bool read=true,written=true,atomic{};};
 std::vector<Buffer>buffers;
};
struct HostBuffer:Gen5ReusableHostBuffer{};
Gen5DeferOutputResult buffer_gate(void*,std::span<const Gen5QueuedOutputRequest>requests,
 std::span<Gen5ProtectedOutputTicket>tickets) {
 assert(requests.size()==2&&tickets.size()==2&&!native_submits);++commits;
 for(size_t i=0;i<requests.size();++i){auto&r=requests[i];assert(r.producer&&r.plan&&r.source);
  assert(r.plan->Geometry().mode==0&&r.plan->Geometry().guest_bytes==4096&&r.source->LinearBytes()==4096);
  auto&a=r.producer.Range();tickets[i]={(void*)(uintptr_t(99+i)),i+1,a.address,a.bytes,7};
  if(gate_result!=Gen5DeferOutputResult::Fallback)held_sources.push_back(r.source);
 }
 if(early_observer&&gate_result==Gen5DeferOutputResult::Protected){auto p=held_sources.front();
  observer=std::thread([p]{observer_started=true;assert(p->ConsumeAfterRetirement(nullptr,
   [](void*,auto bytes)noexcept{assert(bytes.size()==4096&&bytes[13]==0x39);return true;}));observer_done=true;});
  auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(5);
  while(!observer_started){assert(std::chrono::steady_clock::now()<deadline);std::this_thread::yield();}
 }
 gates_returned=true;return gate_result;
}
'''
        cpp+=extract.block(text,'std::uintptr_t Gen5ResidentBufferQueueDomain(')
        cpp+='template<class HostBuffer>\n'+extract.block(text,'Gen5DeferOutputResult QueueGen5ResidentComputeBuffers(')
        return cpp+r'''
void start(Presenter&p,Gen5PrivateOutputMappings&maps,Gen5ComputeProgramInfo&program,
 std::vector<HostBuffer>&buffers,std::vector<Gen5PrivateOutputMappings::ProducerReceipt>&receipts,
 std::array<std::array<uint8_t,4096>,3>&data) {
 p.resident_buffer_flow=true;p.queued_completion_recycling=false;g_pending_colors={};
 g_driver_dispatch.vkDestroyImageView=vkDestroyImageView;g_driver_dispatch.vkDestroyImage=vkDestroyImage;
 g_driver_dispatch.vkFreeMemory=vkFreeMemory;
 commit_hook=buffer_gate;validate_hook=validate_every;assert(maps.AddNewPrivate(0x10000,0x10000,7,4096));
 for(unsigned i=0;i<3;++i){data[i].fill(0x39);HostBuffer b;b.buffer=H<VkBuffer>(100+i);
  b.memory=H<VkDeviceMemory>(100+i);b.map=data[i].data();b.size=b.capacity=b.allocation_bytes=4096;
  b.usage=VK_BUFFER_USAGE_STORAGE_BUFFER_BIT|VK_BUFFER_USAGE_TRANSFER_SRC_BIT|VK_BUFFER_USAGE_TRANSFER_DST_BIT;
  buffers.push_back(b);program.buffers.push_back({0x10000+i*4096,4096,true,i<2,false});
  receipts.push_back(maps.CaptureProducer(0x10000+i*4096,4096,7,4096));}
 commits=native_submits=0;gates_returned=false;observer_done=observer_started=false;expected_owners=0;
}
'''

    def test_actual_two_output_commit_early_cpu_observer_gpu_pins_and_original_native_cleanup(self):
        self.execute(self.fixture()+r'''
int main(){for(unsigned scenario=0;scenario<4;++scenario){Presenter p;Gen5PrivateOutputMappings maps;
 Gen5ComputeProgramInfo program;std::vector<HostBuffer>buffers;
 std::vector<Gen5PrivateOutputMappings::ProducerReceipt>receipts;
 std::array<std::array<uint8_t,4096>,3>data;start(p,maps,program,buffers,receipts,data);
 early_observer=scenario==0;gate_result=scenario==1?Gen5DeferOutputResult::Fallback:
  scenario==2?Gen5DeferOutputResult::Fatal:Gen5DeferOutputResult::Protected;
 native_result=scenario==3?VK_ERROR_OUT_OF_HOST_MEMORY:VK_SUCCESS;
 VkCommandBuffer command=H<VkCommandBuffer>(19);VkDescriptorPool pool=H<VkDescriptorPool>(31);
 std::vector<Gen5ResidentBuffers::Pin>inputs;
 auto result=QueueGen5ResidentComputeBuffers(p,program,std::span<HostBuffer>(buffers),receipts,inputs,
  read,write,&maps,command,pool);
 if(observer.joinable())observer.join();
 if(scenario==0){assert(result==Gen5DeferOutputResult::Protected&&commits==1&&native_submits==1&&observer_done);
  assert(!command&&!pool&&!buffers[0].buffer&&!buffers[1].buffer&&!buffers[2].buffer);
  assert(p.queued_draw_count==1&&p.queued_draw_bytes==12288&&p.resident_buffer_dispatches==1);
  auto pin=p.resident_buffers.Find(0x10000,4096,1,VK_BUFFER_USAGE_STORAGE_BUFFER_BIT,16,[](auto){return true;});assert(pin);
  assert(RetireQueuedGen5BeforeBoundary(p)&&!p.queued_draw_count&&!p.queued_draw_bytes&&!inflight);
 }else if(scenario==1){assert(result==Gen5DeferOutputResult::Fallback&&commits==1&&!native_submits);
  assert(command&&pool&&buffers[0].buffer&&buffers[1].buffer&&buffers[2].buffer&&!p.queued_draw_count);
 }else{assert(result==Gen5DeferOutputResult::Fatal&&p.permanently_failed&&commits==1);
  assert(native_submits==unsigned(scenario==3)&&!p.queued_draw_count&&!p.queued_draw_bytes);}
 for(auto&weak:p.resident_buffer_sources)if(auto source=weak.lock()){
  (void)source->FreezeForDeviceClose();if(scenario!=2)assert(source->NativeObjectsClosed());}
 held_sources.clear();p.resident_buffers.ClearLookup();expected_producer.reset();
 assert(!inflight&&!owners);
 }}
''')

    def test_actual_zero_receipt_or_original_credit_pressure_refuses_before_any_gate(self):
        self.execute(self.fixture()+r'''
int main(){for(unsigned scenario=0;scenario<3;++scenario){Presenter p;Gen5PrivateOutputMappings maps;
 Gen5ComputeProgramInfo program;std::vector<HostBuffer>buffers;
 std::vector<Gen5PrivateOutputMappings::ProducerReceipt>receipts;
 std::array<std::array<uint8_t,4096>,3>data;start(p,maps,program,buffers,receipts,data);
 if(scenario==0)receipts[1]={};
 if(scenario==1)p.queued_draw_count=Gen5DeferredDrawLimit;
 if(scenario==2)buffers[0].allocation_bytes=Gen5DeferredDrawBytes+1;
 VkCommandBuffer command=H<VkCommandBuffer>(19);VkDescriptorPool pool=H<VkDescriptorPool>(31);
 std::vector<Gen5ResidentBuffers::Pin>inputs;
 assert(QueueGen5ResidentComputeBuffers(p,program,std::span<HostBuffer>(buffers),receipts,inputs,
  read,write,&maps,command,pool)==Gen5DeferOutputResult::Fallback);
 assert(!commits&&!native_submits&&command&&pool&&buffers[0].buffer&&!p.resident_buffer_dispatches);
 p.queued_draw_count=0;
 }}
''')

    def test_actual_graphics_borrow_subrange_descriptor_dependency_and_stale_pending_refusal(self):
        text=whole.cohort.SOURCE.read_text()
        cpp=self.fixture()+r'''
struct Gen5BufferBinding {bool read=true,written{},atomic{};uint64_t guest_address{},byte_count{};};
struct Gen5PendingAwareMemory {VulkanGen5ReadBytes read{};void*context{};};
bool pending_overlap{};
bool Gen5PendingColorsOverlap(uint64_t,size_t){return pending_overlap;}
'''
        cpp+=extract.block(text,'bool Gen5ReadonlyBufferCandidate(')+'\n'
        cpp+=extract.block(text,'bool BorrowGen5ResidentBuffer(')+'\n'
        barrier_start=text.index('    if(presenter.resident_buffer_flow &&\n            (std::ranges::any_of(vertex_buffers')
        barrier=text[barrier_start:text.index('\n#endif',barrier_start)]
        update=text[text.index('    const auto update_stage_set ='):]
        resource_loop=extract.block(update,'for (const auto resource : binding.resources) {')
        previous_barrier=extract.block(cpp,'void vkCmdPipelineBarrier(')
        cpp=cpp.replace(previous_barrier,previous_barrier.split('{',1)[0]+';',1)
        cpp+=r'''
unsigned buffer_barriers{};
void vkCmdPipelineBarrier(VkCommandBuffer,VkPipelineStageFlags source,VkPipelineStageFlags destination,
 VkDependencyFlags,unsigned n,const VkMemoryBarrier*memory,unsigned,const VkBufferMemoryBarrier*,unsigned,const VkImageMemoryBarrier*) {
 ++buffer_barriers;assert(source==VK_PIPELINE_STAGE_ALL_COMMANDS_BIT);
 assert(destination==(VK_PIPELINE_STAGE_VERTEX_SHADER_BIT|VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT));
 assert(n==1&&memory->srcAccessMask==VK_ACCESS_MEMORY_WRITE_BIT&&memory->dstAccessMask==VK_ACCESS_SHADER_READ_BIT);
}
bool visible(Presenter&presenter,const std::vector<Gen5ReusableHostBuffer>&vertex_buffers,
 const std::vector<Gen5ReusableHostBuffer>&pixel_buffers) {VkCommandBuffer command_buffer=H<VkCommandBuffer>(29);
'''+barrier+r''';return true;}
bool emit_descriptors(const std::vector<Gen5ReusableHostBuffer>&guest_buffers,std::vector<VkDescriptorBufferInfo>&buffer_infos){
 struct{std::vector<unsigned>resources{0};}binding;
'''+resource_loop+r''';return true;}
int main(){Presenter p;Gen5PrivateOutputMappings maps;Gen5ComputeProgramInfo program;std::vector<HostBuffer>buffers;
 std::vector<Gen5PrivateOutputMappings::ProducerReceipt>receipts;std::array<std::array<uint8_t,4096>,3>data;
 start(p,maps,program,buffers,receipts,data);early_observer=false;gate_result=Gen5DeferOutputResult::Protected;
 native_result=VK_SUCCESS;VkCommandBuffer command=H<VkCommandBuffer>(19);VkDescriptorPool pool=H<VkDescriptorPool>(31);
 std::vector<Gen5ResidentBuffers::Pin>inputs;
 assert(QueueGen5ResidentComputeBuffers(p,program,std::span<HostBuffer>(buffers),receipts,inputs,read,write,&maps,command,pool)
  ==Gen5DeferOutputResult::Protected);
 Gen5BufferBinding binding{true,false,false,0x10100,512};Gen5ReusableHostBuffer borrowed;
 p.physical_properties.limits.minStorageBufferOffsetAlignment=256;Gen5PendingAwareMemory memory{read,&maps};
 assert(BorrowGen5ResidentBuffer(p,binding,memory,borrowed));
 assert(borrowed.buffer==H<VkBuffer>(100)&&borrowed.descriptor_offset==256&&borrowed.size==512&&!borrowed.map&&borrowed.readonly_pin);
 auto keep=borrowed;std::vector<Gen5ReusableHostBuffer>vertex{borrowed},pixel;std::vector<VkDescriptorBufferInfo>infos;
 assert(emit_descriptors(vertex,infos)&&infos.size()==1&&infos[0].offset==256&&infos[0].range==512&&infos[0].buffer==borrowed.buffer);
 assert(visible(p,vertex,pixel)&&buffer_barriers==1);
 auto untouched=borrowed;pending_overlap=g_pending_colors.dirty=true;
 assert(!BorrowGen5ResidentBuffer(p,binding,memory,untouched)&&untouched.buffer==borrowed.buffer);
 pending_overlap=g_pending_colors.dirty=false;validate_hook=[](void*,const Gen5ProtectedOutputTicket&){return false;};
 assert(!BorrowGen5ResidentBuffer(p,binding,memory,untouched));validate_hook=validate_every;
 ++binding.guest_address;assert(!BorrowGen5ResidentBuffer(p,binding,memory,untouched));--binding.guest_address;
 binding.written=true;assert(!BorrowGen5ResidentBuffer(p,binding,memory,untouched));binding.written=false;
 assert(RetireQueuedGen5BeforeBoundary(p));p.resident_buffers.ClearLookup();held_sources.clear();
 // All direct descriptor users retain their source independently of lookup/cohort cleanup.
 assert(keep.readonly_pin&&keep.buffer==H<VkBuffer>(100));
 for(auto&weak:p.resident_buffer_sources)if(auto source=weak.lock()){
  assert(source->FreezeForDeviceClose()&&source->NativeObjectsClosed());}
 expected_producer.reset();
}
'''
        self.execute(cpp)


if __name__ == '__main__':
    unittest.main()
