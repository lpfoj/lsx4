"""Execute real legacy->queued boundaries, without a phone launch or FPS claim.

The renderer lookup fixture models caches explicitly. Coordinator and runtime
capture tests execute the production ownership/byte-comparison implementations.
"""
import unittest
from tests import test_ps5_queued_output_execution as queued
from tests import test_exact_snapshot_retry_execution as extract
from tests import test_ps5_shared_sampled_shape_coverage_execution as creation

BASE = queued.BASE
SOURCE = BASE / 'vulkan_presenter.cpp'


class LegacyTransition(unittest.TestCase):
    execute = queued.QueuedOutput.execute

    def test_actual_families_refuse_direct_replacement_but_observation_allows_transition(self):
        self.execute(queued.QueuedOutput().fixture() + r'''
int main(){Model m;Coordinator c;assert(c.Start(&m,Model::Protect,1<<20));
 std::array<uint8_t,4096>memory;memory.fill(0xa7);unsigned reads{},writes{},downloads{};
 auto io=std::make_shared<Canonical>();io->memory=&memory;io->reads=&reads;io->writes=&writes;
 auto plan=Plan::Create({0,17,16,4,4096,1088});auto oldsource=std::make_shared<Source>();
 oldsource->downloads=&downloads;oldsource->value=0x39;
 auto old=Actual::Create(true,plan,io,oldsource);assert(old);
 auto oldticket=c.Prepare(io->range,views,4096,old);assert(oldticket&&c.IsGpuOwned(oldticket));
 auto waiter=std::make_shared<Waiter>();auto p=Q::Prepare(waiter);
 auto rb=std::make_shared<InactiveReadback>();rb->data.fill(0x55);
 auto source=QueuedSource::Create(p.Producer(),rb,std::make_shared<int>(1));
 auto job=QueuedJob::Create(plan,io,source);assert(job);
 std::array<Coordinator::BatchRequest,1>batch{{{io->range,views,4096,job}}};
 // Reproduce lock-in, without weakening either original family contract.
 assert(!job->FullySupersedesQueued(*old)&&!job->FullySupersedes(*old));
 assert(!c.CanPrepareQueuedBatch(batch)&&!c.Prepare(io->range,views,4096,job));
 assert(c.IsGpuOwned(oldticket)&&!downloads&&!reads&&!writes);
 assert(c.ObserveVirtual(A,4096)&&!c.IsGpuOwned(oldticket));
 assert(downloads==1&&reads==1&&writes==1);
 assert(c.CanPrepareQueuedBatch(batch));
 auto ticket=c.Prepare(io->range,views,4096,job);assert(ticket&&c.IsGpuOwned(ticket));
 p.Accept();waiter->release=true;assert(c.ObserveVirtual(A,4096));
 assert(rb->downloads==1&&reads==2&&writes==2&&downloads==1);
 for(unsigned y=0;y<16;++y)for(unsigned x=0;x<256;++x)
  assert(memory[y*256+x]==(x<68?0x55:0xa7)); // ALL original padding survives both.
 assert(c.StopAfterGuestQuiescence());
}
''')

    def test_actual_runtime_comparison_captures_first_owner_and_checks_every_byte(self):
        cpp = queued.QueuedOutput().runtime_fixture()
        method = extract.block((BASE/'runtime_api.cpp').read_text(), '    static bool ComparePrivateProducer(')
        cpp = cpp.replace('class GpuGuestMemoryContext{public:',
                          'class GpuGuestMemoryContext{public:\n'+method, 1)
        self.execute(cpp + r'''
int main(){Model model;start(model);GpuGuestMemoryContext context;
 std::array<uint8_t,4096>expected;expected.fill(0x71);
 Gen5PrivateOutputMappings::ProducerReceipt receipt;
 assert(context.ComparePrivateProducer(&context,base,expected,receipt)&&receipt&&!receipt.InitialGpuTicket());
 auto first=receipt;expected.back()^=1;
 assert(!context.ComparePrivateProducer(&context,base,expected,receipt)&&!receipt);
 expected.back()^=1;guest.back()=0x90; // outside this exact range, never compared as its content
 assert(context.ComparePrivateProducer(&context,base,expected,receipt));
 for(unsigned scenario=0;scenario<6;++scenario){
  g_ps5_outputs_admit=scenario!=0;g_runtime.shutdown_requested=scenario==1;
  context.admitted_generation_=scenario==2?6:7;
  g_runtime.mappings.value.protection=scenario==3?1:3;
  Snapshot snapshot;if(scenario==4){snapshot.ranges.push_back({base+1,std::vector<uint8_t>(1)});
   g_active_submit_resource_snapshot=&snapshot;}
  if(scenario==5)assert(g_ps5_output_mappings.Expose(base,1));
  assert(!context.ComparePrivateProducer(&context,base,expected,receipt)&&!receipt);
  g_active_submit_resource_snapshot=nullptr;
 }
 assert(!model.count&&!g_ps5_immutable_pages.calls); // comparison never arms a gate
 assert(g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')

    def test_actual_renderer_preserves_default_and_queued_reuse_but_observes_old_family(self):
        body = extract.block(SOURCE.read_text(), 'if (compare_color_source) for (unsigned slot = 0; slot < color_count; ++slot) {')
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n'+queued.include('gen5_private_output_mappings.h')+r'''
#include <cassert>
#include <memory>
#include <array>
using namespace Lsx4::Ps5Desktop;
struct Source{Gen5ProtectedOutputTicket ticket{(void*)1,1,0x10000,4096,7};
 const auto&Ticket()const{return ticket;}};
using Pin=std::shared_ptr<Source>;
unsigned scenario,old_lookups,compares,reads,inherits;Pin old=std::make_shared<Source>(),live=std::make_shared<Source>();
bool validate(void*,const Gen5ProtectedOutputTicket&){return true;}
auto ResolveVulkanGen5CheckProtectedOutput(auto){return validate;}
bool inherit(void*opaque,const Gen5ProtectedOutputTicket&t,Gen5PrivateOutputMappings::ProducerReceipt&out){
 ++inherits;out=static_cast<Gen5PrivateOutputMappings*>(opaque)->CaptureProtectedProducer(t,4096);return bool(out);}
auto ResolveVulkanGen5InheritPrivateProducer(auto,auto){return inherit;}
bool compare(void*opaque,uint64_t a,std::span<const uint8_t>b,Gen5PrivateOutputMappings::ProducerReceipt&out){
 ++compares;assert(a==0x10000&&b.size()==4096);out={};if(scenario==3)return false;
 out=static_cast<Gen5PrivateOutputMappings*>(opaque)->CaptureProducer(a,b.size(),7,4096);return bool(out);}
using Compare=decltype(&compare);
Compare ResolveVulkanGen5ComparePrivateProducer(auto,auto){return scenario==4?nullptr:compare;}
bool normal_compare(void*,uint64_t,std::span<const uint8_t>){++reads;return true;}
struct Cache{template<class...T>Pin Find(T&&...){return scenario==2?live:Pin{};}};
template<class...T>Pin FindGen5ProtectedAttachmentCopy(T&&...){++old_lookups;return old;}
std::array<uint8_t,4096>expected;
template<class A,class B,class C,class D,class F>Pin FindGen5PublishedAttachmentCopy(A&,B,C,D,F&&f){return f(expected)?old:Pin{};}
struct Shape{uint64_t address;unsigned width,height,tile,element,format;size_t guest,linear;};
using Gen5PublishedSampledImage=Shape;using Gen5PublishedSampledKey=std::array<uint64_t,1>;
bool TryMakeGen5PublishedSampledShapeKey(Shape,Gen5PublishedSampledKey&){return true;}
struct Presenter{bool queued_output_flow{},protected_output=true;Cache queued_sampled_images;
 int protected_sampled_images{},graphics_sampled_shared_images{};unsigned graphics_pipeline_device_generation=1;
 struct{unsigned hits{};}protected_output_stats;unsigned published_attachment_copy_hits{},published_attachment_copy_bytes{};};
void lookup(Presenter&presenter,Gen5PrivateOutputMappings&maps){
 auto submitted_read_bytes=1,submitted_write_bytes=2;void*submitted_memory_context=&maps;
 auto compare_color_source=normal_compare;unsigned color_count=1,color_mask=1,render_width=17,render_height=16;
 struct Color{uint64_t address=0x10000;unsigned tile=0,format=1,number{},order{};};
 struct{struct{std::array<Color,1>slots;}color_targets;}draw;
 struct Image{unsigned element_bytes=4,format=1;size_t guest_size=4096,linear_size=1088;};
 std::array<Image,1>color_images;
 std::array<Pin,1>queued_color_copy_sources,protected_color_copy_sources,color_copy_sources;
 std::array<Gen5PrivateOutputMappings::ProducerReceipt,1>color_producers;
'''+body+r'''
 if(scenario==0){assert(old_lookups==1&&protected_color_copy_sources[0]&&!compares&&!inherits&&!color_producers[0]);}
 if(scenario==1){assert(!old_lookups&&color_copy_sources[0]&&compares==1&&!reads&&!inherits);
  assert(color_producers[0]&&!color_producers[0].InitialGpuTicket());}
 if(scenario==2){assert(queued_color_copy_sources[0]&&inherits==1&&!old_lookups&&!compares&&!reads);
  assert(color_producers[0].InitialGpuTicket());}
 if(scenario>=3){assert(!old_lookups&&!color_copy_sources[0]&&!color_producers[0]&&!inherits);}
}
int main(){for(scenario=0;scenario<5;++scenario){Presenter p;p.queued_output_flow=scenario!=0;
 Gen5PrivateOutputMappings maps;assert(maps.AddNewPrivate(0x10000,4096,7,4096));
 old_lookups=compares=reads=inherits=0;lookup(p,maps);}}
''')

    def test_legacy_color_cache_without_creation_receipt_cannot_seed_queued_admission(self):


        generated=[]
        fixture=creation.SharedSampledShapeCoverage()
        fixture.execute=lambda text, **options: generated.append(options.get('preamble','')+text)
        fixture.test_actual_create_image_ci_keeps_raw_extents_format_usage_and_caps()
        preamble=generated[0].split('int main(){',1)[0]
        text=SOURCE.read_text()
        create=extract.block(text,'const auto create_image =')+';\n'
        start=text.index('const bool retain_color=')
        selection=text[start:text.index('bool color_publication_complete',start)]

        preamble=preamble.replace('graphics_readonly_buffers_diagnostic{};',
                                  'graphics_readonly_buffers_diagnostic{},queued_output_flow{};')
        creation.SharedSampledShapeCoverage.execute(self,preamble+r'''
int main(){Presenter presenter;bool reuse_images=false;VkResult image_create_failure=VK_SUCCESS;
'''+create+r'''
 Image n;n.format=VK_FORMAT_R8G8B8A8_UNORM;n.image=H<VkImage>(7);n.memory=H<VkDeviceMemory>(8);
 n.view=H<VkImageView>(9);n.allocation_bytes=8192;n.retained_hit=true;
 assert(create_image(n,17,16,1,1,VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT,9));
 assert(!n.published_sampled_creation.admitted&&!creates);
 struct{bool native_raster_domain=true;}draw;bool native_colors=true;unsigned color_count=1;
 struct Selection{bool retained_colors_diagnostic=true,render_capture{},queued_output_flow{};}choice;
 for(bool queued:{false,true}){choice.queued_output_flow=queued;
  {auto&presenter=choice;
'''+selection+r'''
   assert(retain_color==!queued);}
 }
}
''',preamble='')


if __name__ == '__main__':
    unittest.main()
