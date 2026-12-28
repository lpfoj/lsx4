"""Actual depth/stencil/HTILE owners and atomic11-output runtime batch.

PFN/permission seams are modeled explicitly; NOT whole renderer/gameplay proof.
"""
import unittest
from tests import test_ps5_queued_image_cache_execution as images
from tests import test_ps5_queued_output_execution as queued
from tests import test_ps5_lazy_gpu_readback_execution as lazy
from tests import test_ps5_pending_retile_wiring_execution as vulkan


class QueuedDepth(unittest.TestCase):
    execute=queued.QueuedOutput.execute

    def test_one_image_requires_every_depth_stencil_and_htile_ticket_and_cannot_promote_as_retired_color(self):
        vulkan.PendingRetileWiring.execute(self,images.QueuedImages().fixture()+r'''
int main(){auto s=std::make_shared<State>();std::mutex queue;Retired retired;Cache cache;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);auto producer=p.resolution.Producer();
 auto owner=cache.Reserve(retired,7,17,4096,Deleter{s},p,false);assert(owner);Resource resource{77};
 std::array<Gen5ProtectedOutputTicket,3> tickets{ticket,ticket,ticket};
 for(unsigned i=0;i<3;++i){tickets[i].address+=i*4096;tickets[i].version=11+i;}
 owner->TransferCommitted(resource,tickets);assert(!resource.image&&owner->Tickets().size()==3);
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);cache.PublishAccepted(owner);
 unsigned checks{};auto valid=[&](const auto&t){++checks;return t.version>=11&&t.version<=13;};
 auto pin=cache.Find(7,17,valid);assert(pin&&checks==3&&!s->waits);
 assert(producer->AwaitRetirement()&&!owner->PromoteRetired(retired));
 assert(!retired.Find(7,17,[](auto){return true;}));
 checks=0;assert(!cache.Find(7,17,[&](const auto&t){++checks;return t.version!=13;}));
 assert(checks==3&&!images_destroyed);owner.reset();assert(!images_destroyed);
 pin.reset();assert(images_destroyed==1&&!s->live);producer.reset();p.native.reset();s->dead=true;
}
''')

    def test_actual_expanded_htile_source_waits_for_producer_and_matches_original_decoder_and_canonical_layout(self):
        self.execute(queued.QueuedOutput().producer()+queued.include('gen5_queued_output_job.h')+
            queued.include('agc_htile_uniform.h')+r'''
using namespace Lsx4::Ps5Desktop;
int main(){auto waiter=std::make_shared<Waiter>();auto p=Q::Prepare(waiter);
 const auto size=AgcHtileStorageBytes(960,540);assert(size==65536&&size%16384==0);
 const uint32_t word=0xfffff3ffu;std::vector<uint8_t>bytes(size);
 for(size_t offset=0;offset<size;offset+=4)memcpy(bytes.data()+offset,&word,4);
 auto source=Gen5QueuedBytesSource::Create(p.Producer(),std::move(bytes));assert(source&&source->LinearBytes()==size);
 auto plan=Gen5CanonicalImageUpdate::Create({0,16384,1,4,size,size});assert(plan);
 std::atomic<bool>done{};
 struct C{std::shared_ptr<const Gen5CanonicalImageUpdate>plan;}context{plan};
 std::thread cpu([&]{assert(source->ConsumeAfterRetirement(&context,[](void*opaque,std::span<const uint8_t>data)noexcept{
  auto&c=*static_cast<C*>(opaque);AgcDepthAttachment depth;depth.active=true;depth.htile_address=0x8000;
  depth.width=960;depth.height=540;depth.depth_tile=depth.stencil_tile=24;
  depth.depth_format=3;depth.depth_address=0x10000;depth.stencil_address=0x20000;
  AgcDepthRegisters regs;regs.present=1u<<22;AgcHtileUniform decoded;
  assert(!DecodeAgcHtileUniform(regs,depth,data,decoded)&&!decoded.clear_depth&&!decoded.clear_stencil);
  assert(decoded.expanded_word==0xfffff3ffu);
  std::vector<uint8_t>fresh(data.size(),0xa5);assert(c.plan->ValidSpans(data,fresh));
  c.plan->ApplyAdmitted(data,fresh);assert(std::equal(data.begin(),data.end(),fresh.begin()));return true;
 }));done=true;});
 p.Accept();until([&]{return waiter->entered.load();});assert(!done&&waiter->waits==1);
 waiter->release=true;cpu.join();assert(done&&waiter->waits==1);
}
''')

    def test_actual_runtime_commits_eleven_outputs_in_one_epoch_and_still_refuses_twelve_before_any_gate(self):
        fixture=queued.QueuedOutput().runtime_fixture().replace(
            'Gen5GpuOutputCoordinator<Mailbox,4>', 'Gen5GpuOutputCoordinator<Mailbox,16>').replace(
            'alignas(4096) std::array<uint8_t,16384>guest;', 'alignas(4096) std::array<uint8_t,65536>guest;')
        self.execute(fixture+r'''
int main(){Model model;start(model);g_runtime.mappings.value.bytes=guest.size();
 Gen5ProtectedCanonicalIo::bytes.assign(guest.size(),0xa5);GpuGuestMemoryContext context;
 auto waiter=std::make_shared<Waiter>();auto prep=Q::Prepare(waiter);auto producer=prep.Producer();
 auto plan=Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088});assert(plan);
 std::array<Gen5QueuedOutputRequest,12>requests;std::array<Gen5ProtectedOutputTicket,12>tickets;
 for(unsigned i=0;i<12;++i){std::array<uint8_t,4096>initial;
  assert(context.CapturePrivateProducer(&context,base+i*4096,initial,requests[i].producer));
  auto data=std::make_shared<InactiveReadback>();data->data.fill(0x30+i);
  requests[i].plan=plan;requests[i].source=QSource::Create(producer,data,std::make_shared<int>(i));assert(requests[i].source);
 }
 assert(context.CommitQueuedOutputs(&context,requests,tickets)==Gen5DeferOutputResult::Fallback&&!model.count);
 assert(context.CommitQueuedOutputs(&context,std::span<const Gen5QueuedOutputRequest>(requests).first(11),
  std::span<Gen5ProtectedOutputTicket>(tickets).first(11))==Gen5DeferOutputResult::Protected);
 assert(model.count==11&&g_ps5_immutable_pages.calls==11);for(unsigned i=0;i<11;++i)assert(tickets[i]);
 prep.Accept();waiter->release=true;assert(g_ps5_gpu_outputs.ObserveVirtual(base,11*4096));assert(waiter->waits==1);
 for(unsigned i=0;i<11;++i)for(unsigned y=0;y<16;++y)for(unsigned x=0;x<256;++x)
  assert(Gen5ProtectedCanonicalIo::bytes[i*4096+y*256+x]==(x<68?0x30+i:0xa5));
 assert(g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')

    def test_real_readback_pool_reuses_color_depth_aspects_and_refuses_combined_depth_stencil(self):
        generated=[];fixture=lazy.LazyGpuReadback();fixture.execute=generated.append
        fixture.test_real_owner_deferred_submit_errors_freeze_and_private_command_pool()
        prefix=generated[0].split('int main(){',1)[0]
        prefix=prefix.replace('unsigned live{},step{}','unsigned recorded_aspect{};unsigned live{},step{}')
        prefix=prefix.replace('recorded_image=(unsigned)(uintptr_t)image;',
            'recorded_aspect=p->imageSubresource.aspectMask;recorded_image=(unsigned)(uintptr_t)image;')
        vulkan.PendingRetileWiring.execute(self,prefix+r'''
int main(){std::mutex queue;VkPhysicalDeviceMemoryProperties props{};props.memoryTypeCount=1;
 props.memoryTypes[0].propertyFlags=VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_COHERENT_BIT|VK_MEMORY_PROPERTY_HOST_CACHED_BIT;
 auto pool=std::make_shared<Readback::Pool>();
 const auto prepare=[&](VkImageAspectFlags aspect){return Readback::PrepareForRetiredProducer(Api{},queue,
  H<VkDevice>(1),H<VkQueue>(2),3,props,std::make_shared<int>(7),H<VkImage>(8),16,16,1024,1<<20,pool,aspect);};
 auto color=prepare(VK_IMAGE_ASPECT_COLOR_BIT);assert(color&&recorded_aspect==VK_IMAGE_ASPECT_COLOR_BIT);
 const auto allocations_before=allocations;color.reset();
 auto depth=prepare(VK_IMAGE_ASPECT_DEPTH_BIT);assert(depth&&recorded_aspect==VK_IMAGE_ASPECT_DEPTH_BIT&&resets==1);
 assert(allocations==allocations_before&&pool->Stats().hits==1);
 assert(depth->ActivateAfterRetirement(true));assert(depth->ConsumeRetired(nullptr,[](void*,auto data)noexcept{
  assert(data.size()==1024);for(auto value:data)assert(value==0x39);return true;}));
 depth.reset();assert(!prepare(VK_IMAGE_ASPECT_DEPTH_BIT|VK_IMAGE_ASPECT_STENCIL_BIT));
 pool->Close();assert(!live&&!inflight);
}
''')


if __name__=='__main__':unittest.main()
