"""Publication-only color ownership never widens the original sampled contract."""
import unittest
from tests import test_ps5_published_sampled_image_execution as sampled
from tests import test_ps5_queued_output_execution as queued

class QueuedColorAdmission(unittest.TestCase):
    execute=sampled.PublishedSampledImage.execute

    def fixture(self):
        return sampled.PREAMBLE+'\n#include "gen5_queued_color_admission.h"\n'+r'''
void tiny(Fixture&f){f.shape.width=f.shape.height=1;f.shape.linear_bytes=4;
 f.image.extent={1,1,1};f.image.usage=VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT|
  VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT;}
bool queued(Fixture&f,Gen5PublishedSampledKey&key,bool&sampleable){return Gen5QueuedColorCreationCompatible(
 f.receipt,f.shape,f.image,f.view,key,sampleable);}
'''

    def test_transfer_only_and_tiny_exact_bytes_get_distinct_non_sampled_keys(self):
        self.execute(self.fixture()+r'''
int main(){Fixture f;Gen5PublishedSampledKey original{},key{};bool sampleable=false;
 assert(Gen5PlannedSampledCreationCompatible(f.receipt,f.shape,f.image,f.view,original));
 assert(queued(f,key,sampleable)&&sampleable&&key==original);
 f.image.usage&=~VK_IMAGE_USAGE_SAMPLED_BIT;key={77};sampleable=true;
 assert(!Gen5PlannedSampledCreationCompatible(f.receipt,f.shape,f.image,f.view,original));
 assert(queued(f,key,sampleable)&&!sampleable&&key[0]==UINT64_C(0x5155455545445241));
 auto large=key;tiny(f);assert(queued(f,key,sampleable)&&!sampleable&&key!=large);
 auto transfer_key=key;f.image.usage|=VK_IMAGE_USAGE_SAMPLED_BIT;
 assert(queued(f,key,sampleable)&&!sampleable&&key!=transfer_key);
 // Its byte layout still uses the ORIGINAL converter's full padded footprint.
 assert(f.shape.guest_bytes==65536&&f.shape.linear_bytes==4);
 assert(!Gen5PublishedSampledShapeEligible(f.shape));
 assert(!Gen5RetiredSampledCreationCompatible(true,f.receipt,f.shape,f.image,f.view,original));
}
''',preamble='')

    def test_all_ownership_creation_format_and_full_byte_guards_stay_fail_closed(self):
        self.execute(self.fixture()+r'''
int main(){for(unsigned n=0;n<42;++n){Fixture f;tiny(f);Gen5PublishedSampledKey key{77};const auto before=key;bool sampleable=true;
 switch(n){
 case 0:f.receipt.enabled=false;break;case 1:f.receipt.exclusive_owner=false;break;
 case 2:f.receipt.final_release=false;break;case 3:f.receipt.device_failed=true;break;
 case 4:f.receipt.sampled_creation_admitted=false;break;case 5:f.receipt.capture=true;break;
 case 6:f.receipt.depth_alias=true;break;case 7:f.receipt.metadata_alias=true;break;
 case 8:f.receipt.device={};break;case 9:++f.receipt.producer_generation;break;
 case 10:f.receipt.image={};break;case 11:f.receipt.memory={};break;case 12:f.receipt.identity_view={};break;
 case 13:f.receipt.allocation_bytes=0;break;case 14:f.receipt.retired_layout=VK_IMAGE_LAYOUT_TRANSFER_SRC_OPTIMAL;break;
 case 15:f.image.sType=VK_STRUCTURE_TYPE_IMAGE_VIEW_CREATE_INFO;break;case 16:f.image.pNext=&f;break;
 case 17:f.image.flags=VK_IMAGE_CREATE_MUTABLE_FORMAT_BIT;break;case 18:f.image.imageType=VK_IMAGE_TYPE_3D;break;
 case 19:++f.image.extent.width;break;case 20:++f.image.extent.depth;break;case 21:++f.image.mipLevels;break;
 case 22:++f.image.arrayLayers;break;case 23:f.image.samples=VK_SAMPLE_COUNT_2_BIT;break;
 case 24:f.image.tiling=VK_IMAGE_TILING_LINEAR;break;case 25:f.image.usage|=VK_IMAGE_USAGE_STORAGE_BIT;break;
 case 26:f.image.sharingMode=VK_SHARING_MODE_CONCURRENT;break;case 27:++f.image.queueFamilyIndexCount;break;
 case 28:f.image.initialLayout=VK_IMAGE_LAYOUT_GENERAL;break;case 29:f.view.image=handle<VkImage>(99);break;
 case 30:f.view.viewType=VK_IMAGE_VIEW_TYPE_2D_ARRAY;break;case 31:f.view.components.r=VK_COMPONENT_SWIZZLE_ONE;break;
 case 32:f.view.subresourceRange.aspectMask=VK_IMAGE_ASPECT_DEPTH_BIT;break;case 33:++f.view.subresourceRange.levelCount;break;
 case 34:++f.view.subresourceRange.baseArrayLayer;break;case 35:++f.shape.address;break;
 case 36:--f.shape.guest_bytes;break;case 37:++f.shape.linear_bytes;break;case 38:f.shape.tile=30;break;
 case 39:f.shape.width=0;break;case 40:f.shape.format=f.image.format=f.view.format=VK_FORMAT_BC1_RGBA_UNORM_BLOCK;break;
 case 41:f.shape.address=UINT64_MAX-255;break;
 }
 assert(!queued(f,key,sampleable)&&!sampleable&&key==before);
}}
''',preamble='')

    def test_actual_runtime_publishes_one_tiny_texel_and_preserves_every_original_padding_byte(self):
        cpp=queued.QueuedOutput().runtime_fixture().replace(
            'std::array<uint8_t,1088> data{}','std::array<uint8_t,4> data{}').replace(
            'std::array<uint8_t,16384>guest','std::array<uint8_t,65536>guest')
        queued.QueuedOutput.execute(self,cpp+r'''
int main(){Model model;start(model);g_runtime.mappings.value.bytes=guest.size();
 Gen5ProtectedCanonicalIo::bytes.assign(guest.size(),0xa5);GpuGuestMemoryContext context;
 auto waiter=std::make_shared<Waiter>();auto prep=Q::Prepare(waiter);
 std::array<Gen5QueuedOutputRequest,1>requests;std::array<Gen5ProtectedOutputTicket,1>tickets;
 std::array<uint8_t,65536>initial;
 assert(context.CapturePrivateProducer(&context,base,initial,requests[0].producer));
 requests[0].plan=Gen5CanonicalImageUpdate::Create({27,1,1,4,65536,4});assert(requests[0].plan);
 auto readback=std::make_shared<InactiveReadback>();readback->data.fill(0x39);
 requests[0].source=QSource::Create(prep.Producer(),readback,std::make_shared<int>(17));
 assert(context.CommitQueuedOutputs(&context,requests,tickets)==Gen5DeferOutputResult::Protected);
 assert(tickets[0]&&model.count==1&&!readback->downloads);
 prep.Accept();waiter->release=true;assert(g_ps5_gpu_outputs.ObserveVirtual(base,1));
 assert(readback->downloads==1&&waiter->waits==1);
 for(size_t i=0;i<guest.size();++i)assert(Gen5ProtectedCanonicalIo::bytes[i]==(i<4?0x39:0xa5));
 assert(g_ps5_gpu_outputs.StopAfterGuestQuiescence());
}
''')

if __name__=='__main__':unittest.main()
