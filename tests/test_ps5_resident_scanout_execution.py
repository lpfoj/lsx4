"""Actual raw GPU scanout conversion, full keys, physical tickets and fence pins.

Host correctness gates only: not phone coverage, Vulkan execution or an FPS gain.
"""
import unittest
from tests import test_ps5_queued_image_cache_execution as images
from tests import test_exact_snapshot_retry_execution as extract

BASE=images.BASE

class ResidentScanout(unittest.TestCase):
    execute=images.QueuedImages.execute

    def test_actual_linear_shader_matches_every_cpu_texel_and_rounding_value(self):
        shader=(BASE/'gen5_resident_scanout.comp').read_text()
        body=extract.block(shader,'void main()').replace('void main()','void shade()')
        body=body.replace('gl_GlobalInvocationID.x','test_x').replace('gl_WorkGroupID.y','test_y')
        self.execute('#include "'+(BASE/'gen5_gpu_scanout_plan.h').as_posix()+'"\n'+r'''
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;using uint=std::uint32_t;
struct Params{uint width,height,macro_columns,table_word,format;}p;
struct Buffer{std::vector<uint> words;}src,dst;
uint test_x,test_y;
'''+body+r'''
int main(){
 for(auto format:{0x8000000022000000ull,0x8000000000000000ull,
                  0x8100000022000000ull,0x8100000000000000ull})
 for(auto shape:{std::pair{1u,1u},std::pair{127u,129u},std::pair{960u,540u},std::pair{1920u,1080u}}){
  auto [w,h]=shape;auto plan=MakeGen5GpuScanoutPlan(w,h,format);assert(plan.valid);
  p={w,h,0,0,plan.push[4]};src.words.resize(w*h);dst.words.assign(w*h,0xdeadbeef);
  for(size_t i=0;i<src.words.size();++i)src.words[i]=uint(i*2654435761u+17u);
  for(test_y=0;test_y<h;++test_y)for(test_x=0;test_x<plan.groups[0]*128;++test_x)shade();
  for(size_t i=0;i<src.words.size();++i){uint oracle{};
   assert(ConvertAgcVideoOut32Texel(src.words[i],format,oracle)&&oracle==dst.words[i]);}
 }
 for(uint order:{0u,1u})for(uint alpha=0;alpha<4;++alpha)for(uint v=0;v<1024;++v){
  p={1,1,0,0,2u|order};src.words.assign(1,v|((1023-v)<<10)|((v^511u)<<20)|(alpha<<30));
  dst.words.resize(1);test_x=test_y=0;shade();uint oracle{};
  assert(ConvertAgcVideoOut32Texel(src.words[0],order?0x8100000022000000ull:
      0x8100000000000000ull,oracle)&&oracle==dst.words[0]);
 }
}
''')

    def test_complete_interpretation_key_and_every_refusal(self):
        self.execute(images.QueuedImages().fixture()+'#include "'+(BASE/'gen5_resident_scanout.h').as_posix()+'"\n'+r'''
struct R{unsigned image=77;VkImageLayout retired_layout=VK_IMAGE_LAYOUT_GENERAL;
 VkImageUsageFlags creation_usage=VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT|
 VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT|VK_IMAGE_USAGE_SAMPLED_BIT;};
int main(){const auto address=0x2000000000ull;const unsigned w=960,h=540;
 const auto bytes=AgcVideoOut32StorageBytes(w,h);R r;
 for(auto f:{VK_FORMAT_R8G8B8A8_UNORM,VK_FORMAT_R8G8B8A8_SRGB,VK_FORMAT_B8G8R8A8_UNORM,
             VK_FORMAT_A2B10G10R10_UNORM_PACK32}){
  Gen5PublishedSampledImage s{address,w,h,27,4,f,bytes,size_t(w)*h*4};Gen5PublishedSampledKey key;
  assert(TryMakeGen5QueuedPublicationKey(s,r.creation_usage,key));
  assert(Gen5ResidentScanoutMatches(key,r,address,w,h,0x8000000022000000ull));
  for(unsigned i=0;i<key.size();++i){auto bad=key;bad[i]^=0x12345678;
   assert(!Gen5ResidentScanoutMatches(bad,r,address,w,h,0x8000000022000000ull));}
  if(TryMakeGen5PublishedSampledShapeKey(s,key))
   assert(Gen5ResidentScanoutMatches(key,r,address,w,h,0x8100000000000000ull));
 }
 Gen5PublishedSampledImage s{address,w,h,27,4,VK_FORMAT_R8G8B8A8_UNORM,bytes,size_t(w)*h*4};
 Gen5PublishedSampledKey key;assert(TryMakeGen5PublishedSampledShapeKey(s,key));
 for(unsigned bad=0;bad<9;++bad){auto next=r;auto a=address;auto x=w,y=h;auto fmt=0x8000000022000000ull;
  if(bad==0)a=0;if(bad==1)a++;if(bad==2)x++;if(bad==3)y++;if(bad==4)fmt=0;
  if(bad==5)next.image=0;if(bad==6)next.retired_layout=VK_IMAGE_LAYOUT_UNDEFINED;
  if(bad==7)next.creation_usage=VK_IMAGE_USAGE_SAMPLED_BIT;if(bad==8)a=UINT64_MAX-65535;
  assert(!Gen5ResidentScanoutMatches(key,next,a,x,y,fmt));
 }
}
''')

    def test_weak_transfer_lookup_never_skips_tickets_or_creates_an_owner_credit(self):
        self.execute(images.QueuedImages().fixture()+r'''
int main(){auto s=std::make_shared<State>();std::mutex queue;Retired retired;Cache cache;
 auto p=Native::Prepare(Api{s},queue,H<VkDevice>(1),H<VkQueue>(2),0);assert(p);
 cache.SelectCopyLookup(true);auto owner=cache.Reserve(retired,3,17,4096,Deleter{s},p,false);assert(owner);
 std::array<Gen5ProtectedOutputTicket,3> tickets{ticket,ticket,ticket};
 for(unsigned i=0;i<3;++i){tickets[i].address+=i*4096;tickets[i].version+=i;}
 Resource r{77};owner->TransferCommitted(r,tickets);
 auto match=[](auto key,const auto&r){return key==3&&r.image==77;};
 assert(!cache.FindCopySourceMatching(17,match,[](auto){return true;}));
 assert(p.native->Submit(p.resolution,commands)==VK_SUCCESS);
 auto pin=cache.FindCopySourceMatching(17,match,[](auto){return true;});assert(pin&&!s->waits);
 assert(!cache.FindCopySourceMatching(18,match,[](auto){return true;}));
 for(unsigned bad=0;bad<3;++bad){unsigned calls{};
  assert(!cache.FindCopySourceMatching(17,match,[&](auto t){++calls;return t.version!=tickets[bad].version;}));
  assert(calls==bad+1&&!s->waits&&!images_destroyed);
 }
 cache.SelectCopyLookup(false);assert(!cache.FindCopySourceMatching(17,match,[](auto){return true;}));
 cache.ClearLookup();owner.reset();assert(!images_destroyed); // Actual consumer pin survives.
 pin.reset();assert(images_destroyed==1&&s->waits==1&&!s->live);
 cache.SelectCopyLookup(true);assert(!cache.FindCopySourceMatching(17,match,[](auto){return true;}));
 p.native.reset();s->dead=true;
}
''')

    def test_verbatim_present_fence_and_source_pin_lifetime(self):
        text=(BASE/'vulkan_presenter.cpp').read_text()
        submit=extract.block(text,'bool SubmitFrame(')
        prefix=submit[submit.index('    if (presenter.submission_in_flight'):submit.index('    presenter.pending_guest_target_uses.clear();')]
        self.execute(images.QueuedImages().fixture()+r'''
struct P{bool submission_in_flight=true;VkDevice device=H<VkDevice>(1);VkFence fence=H<VkFence>(2);
 std::vector<int>in_flight_guest_target_uses;std::shared_ptr<const int>resident_scanout_in_flight;};
VkResult status=VK_NOT_READY;VkResult vkGetFenceStatus(VkDevice,VkFence){return status;}
void LogFailure(const char*,VkResult){}
bool poll(P& presenter){
'''+prefix+r'''
return true;}
int main(){P p;auto pin=std::make_shared<const int>(77);std::weak_ptr<const int> weak=pin;
 p.resident_scanout_in_flight=pin;pin.reset();assert(poll(p)&&!weak.expired());
 status=VK_ERROR_UNKNOWN;assert(!poll(p)&&!weak.expired()); // No fake retirement after error.
 status=VK_SUCCESS;assert(poll(p)&&weak.expired()&&!p.submission_in_flight);
}
''')
        resident=extract.block(text,'bool PresentVulkanResidentScanout(')
        self.assertNotIn('read_bytes(',resident)
        self.assertIn('FindCopySourceMatching(',resident)
        self.assertIn('std::all_of(source->Tickets().begin()',resident)
        self.assertLess(submit.index('presenter.resident_scanout_in_flight=scanout->resident'),submit.index('result = vkQueueSubmit('))
        self.assertLess(resident.index('request.resident.reset();'),resident.index('DestroyPresenter(p);'))
        destroy=extract.block(text,'void DestroyPresenter(')
        self.assertLess(destroy.index('WaitForPresenterDeviceRetirement('),destroy.index('resident_scanout_in_flight.reset()'))
        self.assertLess(submit.index('vkCmdCopyImageToBuffer('),submit.index('scanout->resident?presenter.resident_scanout_pipeline.pipeline:'))
        self.assertIn('cpu_guest_bytes=0',resident)
        runtime=(BASE/'runtime_api.cpp').read_text()
        route=extract.block(runtime,'void PresentGuestTextureToAndroid(')
        self.assertLess(route.index('PresentVulkanResidentScanout('),route.index('PresentVulkanNativeScanout('))
        self.assertIn('&GpuGuestMemoryContext::Read,&scanout_memory',route)
        self.assertLess(route.index('IsVulkanResidentScanoutSelected()'),route.index('GpuGuestMemoryContext scanout_memory;'))

if __name__=='__main__':unittest.main()
