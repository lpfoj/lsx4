"""Execute actual immutable-zero source adapter; no GPU/device readiness claim."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_cpu_linear_upload_adapter_execution as cpu


class ZeroUploadSourceAdapter(unittest.TestCase):


    execute = cpu.CpuLinearUploadAdapter.execute
    parts = cpu.CpuLinearUploadAdapter.parts

    def common(self, text):
        preamble = cpu.CpuLinearUploadAdapter.common(self,text)
        return preamble.replace('#include "gen5_shared_sampled_cache.h"',
            '#include "gen5_shared_sampled_cache.h"\n#include "gen5_immutable_zero_upload.h"',1)

    def zero_setup(self):
        text,gfx,body = cpu.CpuLinearUploadAdapter.setup(self)
        actual = support.block(gfx,'    const auto upload_guest_image =')+';\n'



        tracked = actual.replace('std::memset(', 'TrackUploadMemset(')
        self.assertIn('TrackUploadMemset(',tracked)
        body = body.replace(actual,tracked,1)
        body = r'''
size_t upload_memset_calls{},upload_memset_bytes{};
void* TrackUploadMemset(void*p,int value,size_t bytes){++upload_memset_calls;upload_memset_bytes+=bytes;return std::memset(p,value,bytes);}
''' + body + r'''
Gen5SharedGraphicsSampledPin SeedGpu(Fixture&f,size_t index=0){
 f.retain_sampled=true;f.presenter.graphics_sampled_shared_pins_requested=true;ApplyGen5SharedSampledMode(f.presenter);
 const auto&b=f.pixel_program.images[index];const auto&n=f.images[index];
 auto upload_key=MakeGen5ImageUploadKey(b.guest_address,b.tile_mode,n.element_width,n.element_height,n.element_bytes,
  b.depth,n.guest_size/b.depth,n.linear_size/b.depth,n.sampled_mip_zero);
 auto key=MakeGen5RetainedSampledKey(upload_key,n.format,b.type,b.width,b.height,b.depth,n.aspect_mask,n.linear_size,n.guest_size);
 auto source=std::make_unique<uint8_t[]>(n.guest_size);std::memcpy(source.get(),f.canonical.at(b.guest_address).data(),n.guest_size);
 Gen5RetainedImage image{H<VkImage>(901+index*3),H<VkDeviceMemory>(902+index*3),H<VkImageView>(903+index*3),4096};
 auto pin=f.presenter.graphics_sampled_shared_images.AdoptRetired(key,source,n.guest_size,image,4096,1,
  {true,true,true},{f.presenter.device,vkDestroyImageView,vkDestroyImage,vkFreeMemory});
 assert(pin&&!source&&!image.image);return pin;
}
void Next(Fixture&f,size_t index=0){auto&n=f.images[index];assert(n.shared_pin&&n.retained_hit);
 n.shared_pin.reset();n.zero_upload_pin.reset();n.upload_prepared=false;n.retained_hit=false;
 n.retained_sampled=false;n.shared_candidate=false;n.image={};n.memory={};n.view={};
 f.retained_sampled_source_bytes=0;}
'''
        return text,gfx,body

    def test_zero_source_actual_fresh_gpu_hit_probe_and_no_warm_memset_or_allocation(self):
        text,gfx,body = self.zero_setup()
        self.execute(body+r'''
int main(){Fixture f;f.Add();f.read_order.reserve(64);auto gpu=SeedGpu(f);
 f.presenter.graphics_zero_upload_source_diagnostic=true;const auto before=reads;assert(f.Prepare()&&reads==before+1);
 auto&n=f.images[0];assert(n.upload_prepared&&n.retained_hit&&n.shared_pin.get()==gpu.get()&&n.zero_upload_pin);
 assert(n.image==gpu->ResourceValue().image&&n.staging_offset==SIZE_MAX&&!n.linear_upload_pin&&!n.linear_upload_buffer.buffer);
 const auto zero=n.zero_upload_pin;const auto*pointer=f.Probe(0);
 assert(pointer==zero->Bytes().data()&&zero->Bytes().size()==32u*1024u*1024u);
 assert(std::all_of(pointer,pointer+n.linear_size,[](auto b){return b==0;}));
 std::vector<uint8_t>staging(f.staging_size+19,0xD7);f.staging.map=staging.data();f.staging.buffer=H<VkBuffer>(1);
 auto old_memsets=upload_memset_calls;assert(f.Upload(0)&&upload_memset_calls==old_memsets);
 assert(std::all_of(staging.begin(),staging.end(),[](auto b){return b==0xD7;}));
 auto old_copies=copies,old_images=image_creates,old_converted=converted;
 f.Copy();assert(copies==old_copies&&image_creates==old_images&&converted==old_converted);
 const auto allocations_before=allocations_seen,reads_before=reads;fail_new=true;
 for(unsigned use=0;use<32;++use){Next(f);assert(f.Prepare());
  assert(n.zero_upload_pin.get()==zero.get()&&n.shared_pin.get()==gpu.get()&&f.Probe(0)==pointer);
  assert(f.Upload(0)&&upload_memset_calls==old_memsets);f.Copy();}
 assert(fail_new&&allocations_seen==allocations_before&&reads==reads_before+32);fail_new=false;
 assert(copies==old_copies&&image_creates==old_images&&converted==old_converted);
 assert(f.presenter.graphics_zero_upload_source_hits==33&&f.presenter.graphics_zero_upload_source_bytes==33*n.linear_size);
 // Zero bytes are NEVER a substitute for source freshness. A changed final S
 // byte misses the immutable GPU image; the normal CPU-linear route remains.
 Next(f);f.canonical.at(0x10000).back()^=1;assert(f.Prepare());
 assert(!n.retained_hit&&!n.zero_upload_pin&&n.linear_upload_pin&&n.image!=gpu->ResourceValue().image);
 assert(gpu->ResourceValue().image&&zero->Bytes().front()==0&&zero->Bytes().back()==0);
}
''',preamble=self.common(text))

    def test_zero_source_mixed_slots_actual_pack_init_retiled_tables_canaries_and_copy(self):
        text,gfx,body = self.zero_setup()
        self.execute(body+r'''
int main(){Fixture f;f.Add(0x10000);f.Add(0x20000);f.Add(0x30000);f.Add(0,0);
 f.images[3].linear_size=7;f.images[3].guest_size=7;auto gpu=SeedGpu(f);
 f.presenter.graphics_zero_upload_source_diagnostic=true;
 f.depth_bytes={4,1};f.depth_addresses={0x30000,0x50000};
 f.depth_guest_snapshots[0].resize(f.images[2].guest_size,0xA5);f.depth_guest_snapshots[1].resize(40,0xB6);
 f.depth_linear_sizes={4096,40};assert(f.Prepare());
 assert(f.read_order==std::vector<uint64_t>({0x10000,0x20000}));
 assert(f.images[0].zero_upload_pin&&f.images[0].shared_pin&&f.images[0].staging_offset==SIZE_MAX);
 assert(f.images[1].linear_upload_pin&&f.images[1].staging_offset==SIZE_MAX&&!f.images[1].zero_upload_pin);
 assert(f.images[2].staging_offset==0&&f.images[3].staging_offset==4096);
 assert(f.target.staging_offset==4352&&f.color_images[1].staging_offset==4864);
 assert(f.depth_offsets[0]==5632&&f.depth_offsets[1]==9728&&f.staging_size==9768);
 Gen5ColorRetilePlan plan;auto colorS=Gen5GuestImageStorageBytes(32,32,27,4);
 assert(MakeGen5ColorRetilePlan(27,32,32,4,colorS,4096,f.depth_offsets[0],f.staging_size,256,1u<<24,plan));
 f.color_retile_jobs.push_back({0,plan});f.staging_size=plan.staging_end;
 auto complete=f.Complete();assert(complete.size()==6);
 for(auto r:complete)assert(r.offset!=SIZE_MAX&&r.offset+r.bytes<=f.staging_size);
 std::vector<uint8_t>staging(f.staging_size+19,0xD7);f.staging.map=staging.data();f.staging.buffer=H<VkBuffer>(1);
 assert(InitializeGen5MappedUpload(staging,f.staging_size,nullptr,complete,true));
 for(size_t i=4103;i<4352;++i)assert(staging[i]==0);
 for(size_t i=f.staging_size;i<staging.size();++i)assert(staging[i]==0);
 const auto old_memsets=upload_memset_calls;const auto old_reads=reads;
 assert(f.Upload(0)&&f.Upload(1)&&f.Upload(2)&&f.Upload(3)&&reads==old_reads&&upload_memset_calls==old_memsets);
 assert(f.Probe(0)==f.images[0].zero_upload_pin->Bytes().data());
 assert(f.Probe(2)==staging.data()&&f.Probe(3)==staging.data()+4096);
 assert(std::all_of(f.Probe(0),f.Probe(0)+4096,[](auto b){return b==0;}));
 f.Copy();assert(copy_log.size()==3&&copy_log[0].buffer!=f.staging.buffer);
 assert(copy_log[1].buffer==f.staging.buffer&&copy_log[1].region.bufferOffset==0);
 assert(copy_log[2].buffer==f.staging.buffer&&copy_log[2].region.bufferOffset==4096);
 assert(f.images[0].image==gpu->ResourceValue().image&&f.images[0].shared_pin.get()==gpu.get());
}
''',preamble=self.common(text))

    def test_zero_source_disabled_oom_bound_and_partial_read_keep_original_safe_route(self):
        text,gfx,body = self.zero_setup()
        self.execute(body+r'''
int main(){
 for(unsigned fault=0;fault<4;++fault){Fixture f;f.Add();f.read_order.reserve(8);auto gpu=SeedGpu(f);
  // Warm the source scratch while the zero axis is OFF; no source-allocation
  // failure may accidentally consume the intended zero-owner failure here.
  assert(f.Prepare());Next(f);f.presenter.graphics_zero_upload_source_diagnostic=fault!=0;
  if(fault==2)f.presenter.graphics_zero_upload_source=std::make_unique<Gen5ImmutableZeroUpload>();
  if(fault==1||fault==2)fail_new=true;
  if(fault==3)f.read_ok=false;
  const auto before=reads;const bool prepared=f.Prepare();
  if(fault==3){assert(!prepared&&reads==before+1&&!f.images[0].zero_upload_pin&&!f.images[0].retained_hit);continue;}
  assert(prepared&&reads==before+1&&!fail_new);auto&n=f.images[0];
  assert(n.retained_hit&&n.shared_pin.get()==gpu.get()&&!n.zero_upload_pin&&n.staging_offset==0);
  std::vector<uint8_t>staging(f.staging_size,0xD7);f.staging.map=staging.data();f.staging.buffer=H<VkBuffer>(1);
  auto old=upload_memset_calls;assert(f.Upload(0)&&upload_memset_calls==old+1);
  assert(upload_memset_bytes>=n.linear_size&&std::all_of(staging.begin(),staging.begin()+n.linear_size,[](auto b){return b==0;}));
  assert(f.Probe(0)==staging.data());f.Copy();assert(copy_log.empty());
 }
 // A genuine >32MiB native footprint is outside preprepare's stricter whole
 // entry bound. It follows the original full-source GPU-image lookup and its
 // real complete L zero; the small zero owner must not truncate it.
 {Fixture f;f.Add();auto&b=f.pixel_program.images[0];auto&n=f.images[0];
  b.width=n.element_width=4096;b.height=n.element_height=2049;n.linear_size=size_t(4096)*2049*4;
  n.guest_size=Gen5GuestImageStorageBytes(4096,2049,27,4);f.canonical.at(0x10000).resize(n.guest_size,0x63);
  auto gpu=SeedGpu(f);f.presenter.graphics_zero_upload_source_diagnostic=true;auto before=reads;
  assert(f.Prepare()&&reads==before&&!n.upload_prepared&&!n.zero_upload_pin&&!f.presenter.graphics_zero_upload_source);
  std::vector<uint8_t>staging(f.staging_size,0xD7);f.staging.map=staging.data();f.staging.buffer=H<VkBuffer>(1);
  auto old=upload_memset_calls;assert(f.Upload(0)&&reads==before+1&&n.retained_hit&&upload_memset_calls==old+1);
  assert(n.shared_pin.get()==gpu.get()&&!n.zero_upload_pin&&n.linear_size>Gen5ImmutableZeroUpload::MaxBytes);
  assert(std::all_of(staging.begin()+n.staging_offset,staging.begin()+n.staging_offset+n.linear_size,[](auto c){return c==0;}));
 }
}
''',preamble=self.common(text))

    def test_zero_source_does_not_replace_actual_deferred_gpu_image_owner(self):
        text,gfx,body = self.zero_setup()
        at=gfx.index('    std::vector<Gen5SharedGraphicsSampledPin> deferred_shared_pins;')
        reserve=gfx[at:gfx.index('#endif',at)]
        at=gfx.index('        owned.shared_sampled_pins =',at)
        moves=gfx[at:gfx.index('#endif',at)]
        at=gfx.index('        for (auto& image : images) {',at)
        transfer=support.block(gfx[at:],'        for (auto& image : images) {')
        self.execute(body+r'''
Gen5DeferredDrawResources Queue(Presenter&presenter,std::vector<NativeImage>&images){bool deferred_submission=true;
'''+reserve+r'''
 assert(deferred_submission);Gen5DeferredDrawResources owned;
'''+moves+r'''
 owned.images.reserve(images.size());owned.sampled.reserve(images.size());
'''+transfer+r'''
 return owned;}
int main(){Fixture f;f.Add();auto gpu=SeedGpu(f);f.presenter.graphics_zero_upload_source_diagnostic=true;
 assert(f.Prepare());auto zero=f.images[0].zero_upload_pin;auto raw=gpu->ResourceValue().image;
 auto before=destroyed_images;auto draw=Queue(f.presenter,f.images);
 assert(!f.images[0].image&&!f.images[0].shared_pin&&!f.images[0].zero_upload_pin);
 assert(draw.shared_sampled_pins.size()==1&&draw.shared_sampled_pins[0].get()==gpu.get());
 assert(draw.images.empty()&&draw.sampled.empty()&&draw.linear_upload_pins.empty()&&draw.linear_upload_buffers.empty());
 f.presenter.graphics_sampled_shared_images.ClearLookup();gpu.reset();
 assert(destroyed_images==before&&draw.shared_sampled_pins[0]->ResourceValue().image==raw);
 assert(std::all_of(zero->Bytes().begin(),zero->Bytes().begin()+4096,[](auto b){return b==0;}));
 // CPU-only zero observations can outlive their helper but are NEVER the GPU
 // image owner. Existing real-retirement authorization remains with draw.
 f.presenter.graphics_zero_upload_source.reset();assert(zero->Bytes()[4095]==0);
 draw.shared_sampled_pins.clear();assert(destroyed_images==before+1);
}
''',preamble=self.common(text))


if __name__=='__main__':
    unittest.main()
