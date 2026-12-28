"""Execute direct full-content validation, actual runtime method and draw adapter.

No device interaction. GPU retirement is supplied only by the existing adapter's
admitted immutable owners, never inferred from this full-byte comparison.
"""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_shared_sampled_cache_execution as cache_support
from tests import test_ps5_cpu_linear_upload_adapter_execution as adapter_support

ROOT = Path(__file__).resolve().parents[1]


class DirectResident(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_full_byte_comparison_owner_lifetime_and_refusal(self):
        self.execute(cache_support.PREAMBLE + r'''
int main(){
 Cache cache;Key key{};std::vector<uint8_t> fresh(8192);
 for(size_t i=0;i<fresh.size();++i)fresh[i]=uint8_t(i*17);
 auto original=adopt(cache,1,key,fresh);unsigned calls=0;
 auto compare=[&](std::span<const uint8_t> expected){++calls;
  assert(expected.size()==fresh.size());return std::memcmp(expected.data(),fresh.data(),fresh.size())==0;};
 no_alloc=true;
 auto pin=cache.FindReadyCompared(key,fresh.size(),11,compare);
 assert(pin==original&&calls==1&&cache.stats.direct_hits==1&&cache.stats.direct_bytes==8192);
 // Every byte matters, including padding and the last byte; no sampled/hash proof.
 for(size_t i=0;i<fresh.size();++i){fresh[i]^=1;
  assert(!cache.FindReadyCompared(key,fresh.size(),11,compare));fresh[i]^=1;}
 auto before=calls;
 for(size_t i=0;i<key.size();++i){auto other=key;other[i]=1;
  assert(!cache.FindReadyCompared(other,fresh.size(),11,compare));}
 assert(!cache.FindReadyCompared(key,fresh.size(),12,compare));
 assert(!cache.FindReadyCompared(key,fresh.size()-1,11,compare));
 assert(!cache.FindReadyCompared(key,0,11,compare));assert(calls==before);
 assert(!cache.FindReadyCompared(key,fresh.size(),11,[](auto){return false;}));
 assert(cache.LiveBytes()==8192+4096&&cache.LiveOwners()==1);
 cache.ClearLookup();assert(!destroyed[1]&&pin->ResourceValue().handle==1);
 original.reset();assert(!destroyed[1]);pin.reset();assert(destroyed[1]==1&&!cache.LiveBytes());
 no_alloc=false;
}
''')

    def test_actual_runtime_compare_admission_copy_lease_capture_alias_and_aba(self):
        text = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        context = support.block(text, 'class GpuGuestMemoryContext {')
        compare = support.block(context, '    static bool Compare(')
        lease = support.block(context, '    class CopyLease {') + ';'
        owns = support.block(context, '    bool Owns(')
        self.execute(r'''
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <span>
#include <mutex>
#include <vector>
constexpr unsigned LSX4_PS5_GUEST_READ=1;
using Mutex=std::mutex;
struct RegisteredMapping{uint64_t address{},size{},owner_token{};unsigned protection=1;};
unsigned begins{},ends{},copies{};bool lease_enabled=true;
struct GuestMappingRegistry{
 RegisteredMapping mapping;bool found=true;
 static void BeginCopy(){++begins;++copies;}
 static void EndCopy(){assert(copies);--copies;++ends;}
 const RegisteredMapping*Find(uint64_t address,size_t size,unsigned access){
  assert(access==1);return found&&(mapping.protection&access)==access&&address>=mapping.address&&
   size<=mapping.size&&address-mapping.address<=mapping.size-size?&mapping:nullptr;}
};
struct Runtime{Mutex mutex;GuestMappingRegistry mappings;std::atomic<bool>shutdown_requested=false;}g_runtime;
struct Snapshot{uint64_t address{};std::vector<uint8_t>bytes;
 std::span<const uint8_t>CapturedBytes(uint64_t a,size_t size){
  if(a<address||size>bytes.size()||a-address>bytes.size()-size)return {};
  return {bytes.data()+size_t(a-address),size};}};
Snapshot*g_active_submit_resource_snapshot=nullptr;
class GpuGuestMemoryContext{public:
 uint64_t admitted_generation_=7;
 static inline Mutex copy_mutex_;
 static bool CopyLeaseEnabled(){return lease_enabled;}
''' + lease + owns + compare + r'''
};
int main(){
 GpuGuestMemoryContext context;std::vector<uint8_t>guest(8192),expected(8192);
 for(size_t i=0;i<guest.size();++i)guest[i]=expected[i]=uint8_t(i*31);
 uint64_t address=reinterpret_cast<uintptr_t>(guest.data());
 g_runtime.mappings.mapping={address,guest.size(),7,1};
 assert(context.Compare(&context,address,expected));assert(begins==1&&ends==1&&!copies);
 for(size_t i=0;i<guest.size();++i){guest[i]^=1;
  assert(!context.Compare(&context,address,expected));guest[i]^=1;}
 // Physical alias writes change the very same backing and cannot retain a hit.
 auto*alias=guest.data();alias[5001]^=1;assert(!context.Compare(&context,address,expected));alias[5001]^=1;
 lease_enabled=false;auto old_begins=begins;assert(context.Compare(&context,address,expected));assert(begins==old_begins);
 auto before=begins;assert(!context.Compare(nullptr,address,expected));
 assert(!context.Compare(&context,0,expected));assert(!context.Compare(&context,UINT64_MAX-1,expected));
 assert(!context.Compare(&context,address,{}));assert(!context.Compare(&context,address+1,expected));
 g_runtime.mappings.mapping.owner_token=8;assert(!context.Compare(&context,address,expected));
 g_runtime.mappings.mapping.owner_token=0;assert(!context.Compare(&context,address,expected));
 g_runtime.mappings.mapping.owner_token=7;g_runtime.shutdown_requested=true;
 assert(!context.Compare(&context,address,expected));g_runtime.shutdown_requested=false;
 g_runtime.mappings.mapping.protection=0;assert(!context.Compare(&context,address,expected));
 g_runtime.mappings.mapping.protection=1;context.admitted_generation_=0;
 assert(!context.Compare(&context,address,expected));context.admitted_generation_=7;
 Snapshot snapshot{address,expected};g_active_submit_resource_snapshot=&snapshot;
 guest[0]^=1;assert(context.Compare(&context,address,expected)); // same captured source as Read
 snapshot.bytes.back()^=1;assert(!context.Compare(&context,address,expected));
 assert(begins==before&&begins==ends&&!copies);
 assert(g_runtime.mutex.try_lock());g_runtime.mutex.unlock();
 assert(context.copy_mutex_.try_lock());context.copy_mutex_.unlock();
}
''')

    def test_actual_draw_direct_hit_publication_changed_bytes_and_fallback(self):
        fixture = adapter_support.CpuLinearUploadAdapter()
        text, gfx, body = fixture.setup()
        fixture.execute(body + r'''
unsigned compares{};
bool Compare(void*ctx,uint64_t address,std::span<const uint8_t>expected){
 ++compares;assert(!g_pending_colors.dirty);auto&f=*static_cast<Fixture*>(ctx);
 auto&s=f.canonical.at(address);return f.read_ok&&s.size()==expected.size()&&
  std::memcmp(s.data(),expected.data(),s.size())==0;}
auto Seed(Fixture&f){auto&b=f.pixel_program.images[0];auto&n=f.images[0];
 auto upload=MakeGen5ImageUploadKey(b.guest_address,b.tile_mode,n.element_width,n.element_height,n.element_bytes,
  b.depth,n.guest_size,n.linear_size,n.sampled_mip_zero);
 auto key=MakeGen5RetainedSampledKey(upload,n.format,b.type,b.width,b.height,b.depth,n.aspect_mask,n.linear_size,n.guest_size);
 auto s=std::make_unique<uint8_t[]>(n.guest_size);std::memcpy(s.get(),f.canonical.at(b.guest_address).data(),n.guest_size);
 Gen5RetainedImage im{H<VkImage>(99),H<VkDeviceMemory>(98),H<VkImageView>(97),4096};
 return f.presenter.graphics_sampled_shared_images.AdoptRetired(key,s,n.guest_size,im,4096,1,
  {true,true,true},{f.presenter.device,vkDestroyImageView,vkDestroyImage,vkFreeMemory});}
int main(){
 for(unsigned mode=0;mode<7;++mode){Fixture f;f.Add();f.retain_sampled=true;
  f.presenter.graphics_sampled_shared_pins_requested=true;ApplyGen5SharedSampledMode(f.presenter);
  auto gpu=Seed(f);assert(gpu);auto&n=f.images[0];auto before=reads;auto conversions=converted;
  direct_compare_hook=mode==2?nullptr:&Compare;
  if(mode==1)f.canonical.at(0x10000).back()^=1;
  if(mode==3){g_pending_colors.dirty=true;pending_compare_overlap=true;pending_compare_publish_ok=false;}
  if(mode==4){g_pending_colors.dirty=true;pending_compare_overlap=true;pending_compare_publish_hook=+[](void*ctx){
    static_cast<Fixture*>(ctx)->canonical.at(0x10000).back()^=1;return true;};}
  if(mode==5){g_pending_colors.dirty=true;pending_compare_overlap=true;}
  if(mode==6)f.read_ok=false;
  bool ok=f.Prepare();assert(ok==(mode!=3&&mode!=6));
  if(mode==0||mode==5){assert(reads==before&&converted==conversions&&n.shared_pin==gpu&&n.retained_hit);
   assert(n.upload_prepared&&!n.retained_source&&!n.prepared_source&&!n.linear_upload_pin);
   assert(f.presenter.graphics_sampled_shared_images.stats.direct_hits==1);
   assert(f.presenter.graphics_sampled_shared_images.stats.direct_bytes==n.guest_size);
   f.presenter.graphics_sampled_shared_images.ClearLookup();assert(n.shared_pin==gpu);}
  if(mode==1||mode==4)assert(reads==before+1&&converted==conversions+1&&!n.retained_hit&&n.linear_upload_pin);
  if(mode==2)assert(reads==before+1&&converted==conversions&&n.retained_hit);
  if(mode==3)assert(reads==before&&!n.retained_hit&&f.cleanup_calls==1);
  if(mode==6)assert(reads==before+1&&!n.retained_hit&&f.cleanup_calls==1);
  g_pending_colors.dirty=false;pending_compare_overlap=false;pending_compare_publish_ok=true;pending_compare_publish_hook=nullptr;
 }
 assert(compares==5&&pending_compare_publications==3&&pending_compare_breaks==3);
 assert(host_memory.empty());
}
''', preamble=fixture.common(text))


if __name__ == '__main__':
    unittest.main()
