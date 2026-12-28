"""Execute exact-content CPU image memoization and the production swizzle/mip path."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
HEADER = (ROOT / 'src/executor/ps5_desktop/gen5_image_upload_cache.h').as_posix()
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'
PREAMBLE = '#include "'+HEADER+'"\n#include <cassert>\n#include <vector>\nusing namespace Lsx4::Ps5Desktop;\n'


class ImageUploadCache(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_changed_frames_reuse_storage_but_never_stale_contents(self):
        self.execute(PREAMBLE + r'''
#include <cstdlib>
#include <new>
static size_t array_allocations=0;
void* operator new[](size_t n) {
 ++array_allocations; if(auto p=std::malloc(n))return p; throw std::bad_alloc{};
}
void operator delete[](void* p) noexcept {std::free(p);}
int main(){
 Gen5ImageUploadCache cache(32768,2); Gen5ImageUploadKey key{};
 std::vector<uint8_t> source(4096,0x31),out(4096); int generated=0;
 auto produce=[&]{++generated;for(size_t i=0;i<out.size();++i)out[i]=source[i]^0xa5;return true;};
 assert(cache.Upload(true,key,source,out,produce));
 const auto allocations=array_allocations;assert(allocations==2);
 for(unsigned frame=0;frame<16;++frame){
  source[(frame*273u)%source.size()]^=uint8_t(frame+1);
  assert(cache.Upload(true,key,source,out,produce));
  assert(array_allocations==allocations&&cache.RetainedBytes()==8192&&cache.EntryCount()==1);
  for(size_t i=0;i<out.size();++i)assert(out[i]==(source[i]^0xa5));
 }
 assert(generated==17&&cache.stats.hits==0&&cache.stats.generated_bytes==17u*4096);
 // A real hit still copies the new result; no regeneration or allocation.
 std::fill(out.begin(),out.end(),0);
 assert(cache.Upload(true,key,source,out,produce));
 assert(generated==17&&cache.stats.hits==1&&array_allocations==allocations);
 for(size_t i=0;i<out.size();++i)assert(out[i]==(source[i]^0xa5));
 // Partial generation cannot poison either old or new source identity.
 source.back()^=0x44;
 assert(!cache.Upload(true,key,source,out,[&]{out[0]=7;return false;}));
 assert(cache.EntryCount()==0&&cache.RetainedBytes()==0);
 source.back()^=0x44;
 assert(cache.Upload(true,key,source,out,produce)&&generated==18);
 assert(array_allocations==allocations+2);
}
''')

    def test_large_candidate_is_bounded_exact_and_default_unchanged(self):
        self.execute(PREAMBLE + r'''
int main(){
 std::vector<uint8_t> src(9u*1024u*1024u,0x36),out(src.size());
 Gen5ImageUploadKey key{};int generated=0;
 auto fill=[&]{++generated;std::memcpy(out.data(),src.data(),src.size());return true;};
 Gen5ImageUploadCache original;
 assert(original.Upload(true,key,src,out,fill));
 assert(original.Upload(true,key,src,out,fill));
 assert(generated==2&&original.stats.requests==0&&original.RetainedBytes()==0);
 Gen5ImageUploadCache candidate(32u*1024u*1024u,2,24u*1024u*1024u);
 assert(candidate.Upload(true,key,src,out,fill)&&generated==3);
 std::fill(out.begin(),out.end(),0xBA);
 assert(candidate.Upload(true,key,src,out,fill)&&generated==3&&out==src);
 src.back()^=0x8B;
 assert(candidate.Upload(true,key,src,out,fill)&&generated==4&&out==src);
 assert(candidate.stats.hits==1&&candidate.stats.generated_bytes==2u*src.size());
 assert(candidate.RetainedBytes()==src.size()+out.size());
 // Denied generation must not be recorded, even with a cached previous key.
 src.back()^=1;
 assert(!candidate.Upload(true,key,src,out,[]{return false;}));
 assert(candidate.RetainedBytes()==0);
}
''')

    def test_full_bytes_key_sizes_failure_disabled_and_lru(self):
        self.execute(PREAMBLE + r'''
int main() {
 Gen5ImageUploadCache cache(32768,2);
 Gen5ImageUploadKey key{};
 std::vector<uint8_t> source(4096,0x19), out(4096,0xff); int calls=0;
 auto generate=[&](){++calls; for(size_t i=0;i<out.size();++i)out[i]=source[i]^0xa7; return true;};
 assert(cache.Upload(true,key,source,out,generate) && calls==1);
 auto expected=out; std::fill(out.begin(),out.end(),0);
 assert(cache.Upload(true,key,source,out,generate) && out==expected && calls==1);
 // Every byte, including the final byte, participates; no hash/sample shortcut.
 for(size_t i:{0u,2048u,4095u}) {
  source[i]^=0x43;
  const auto prior=calls; assert(cache.Upload(true,key,source,out,generate) && calls==prior+1);
  for(size_t j=0;j<out.size();++j)assert(out[j]==(source[j]^0xa7));
 }
 // Every interpretation field must be exact, not just the allocation address.
 for(size_t i=0;i<key.size();++i) {
  ++key[i];const auto prior=calls;
  assert(cache.Upload(true,key,source,out,generate) && calls==prior+1);
 }
 const auto prior=calls;
 assert(cache.Upload(false,key,source,out,generate) && calls==prior+1);
 source.back()^=3; const auto hits=cache.stats.hits;
 assert(!cache.Upload(true,key,source,out,[&](){out[0]=11;return false;}));
 assert(cache.stats.hits==hits);
 assert(cache.Upload(true,key,source,out,generate) && calls==prior+2);
 // Different span lengths cannot read cached data beyond their extent.
 assert(cache.Upload(true,key,source,std::span(out).first(4095),[&](){++calls;return true;}));
 assert(calls==prior+3);
 Gen5ImageUploadCache lru(16384,2); key={};
 auto fill=[&](){++calls;std::fill(out.begin(),out.end(),9);return true;};
 assert(lru.Upload(true,key,source,out,fill));
 auto second=key;second[0]=1;assert(lru.Upload(true,second,source,out,fill));
 assert(lru.Upload(true,key,source,out,fill)); // promote first
 auto third=key;third[0]=2;assert(lru.Upload(true,third,source,out,fill));
 assert(lru.RetainedBytes()==16384 && lru.EntryCount()==2);
 const auto after=calls;
 assert(lru.Upload(true,key,source,out,fill) && calls==after);
 assert(lru.Upload(true,second,source,out,fill) && calls==after+1);
 Gen5ImageUploadCache tiny(1,2);
 assert(tiny.Upload(true,key,source,out,fill) && tiny.RetainedBytes()==0);
 Gen5ImageUploadCache zero(16384,0);
 assert(zero.Upload(true,key,source,out,fill) && zero.EntryCount()==0);
}
''')

    def test_actual_swizzle_mip_and_mutated_fresh_sources(self):
        source=SOURCE.read_text()
        helpers='\n'.join(execution.block(source,s) for s in [
            'bool GetGen5SwizzlePattern(', 'bool TransformGen5GuestImage(', 'bool UploadAgcSampledMipZero('])
        swizzle=(ROOT/'src/executor/ps5_desktop/agc_native_swizzle.h').as_posix()
        self.execute(PREAMBLE+'#include "'+swizzle+'"\n'
            'inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}\n'
            'inline int __builtin_popcount(unsigned v){return std::popcount(v);}\n'+helpers+r'''
int main() {
 Gen5ImageUploadCache cache;
 for(unsigned tile:{5u,9u,24u,27u})for(unsigned bytes:{1u,2u,4u,8u,16u})
 for(auto shape:{std::pair{127u,65u},std::pair{400u,64u}}) {
  if(tile==24 && bytes==16)continue;
  auto [w,h]=shape;AgcSampledMipZero mip;assert(PlanAgcSampledMipZero(w,h,bytes,6,tile,mip));
  std::vector<uint8_t> raw(mip.total_bytes), out(size_t(w)*h*bytes+16,0xcd), expected(out.size(),0xcd);
  for(size_t i=0;i<raw.size();++i)raw[i]=uint8_t((i*19)^(i>>7));
  const auto linear=std::span(out).first(out.size()-16);
  auto key=MakeGen5ImageUploadKey(0x500000000, tile,w,h,bytes,1,raw.size(),linear.size(),mip);
  int calls=0;
  auto produce=[&](){++calls;return UploadAgcSampledMipZero(mip,raw,linear,tile,w,h,bytes);};
  assert(UploadAgcSampledMipZero(mip,raw,std::span(expected).first(linear.size()),tile,w,h,bytes));
  assert(cache.Upload(true,key,raw,linear,produce) && calls==1 && out==expected);
  std::fill(linear.begin(),linear.end(),0);
  assert(cache.Upload(true,key,raw,linear,produce) && calls==1 && out==expected);
  // Other mip/padding mutation still invalidates: no fresh input bytes omitted.
  raw.back()^=0x9b;
  assert(UploadAgcSampledMipZero(mip,raw,std::span(expected).first(linear.size()),tile,w,h,bytes));
  assert(cache.Upload(true,key,raw,linear,produce) && calls==2 && out==expected);
  assert(cache.RetainedBytes()<=64u*1024u*1024u && cache.EntryCount()<=32);
 }
}
''')

    def test_native_readonly_fresh_admission_before_cache_and_lifetime(self):
        source=SOURCE.read_text()
        compute=execution.block(source,'bool ExecuteVulkanGen5ComputeImages(')
        graphics=execution.block(source,'bool ExecuteVulkanGen5Graphics(')
        for body in [compute,graphics]:
            self.assertIn('const std::lock_guard lock{g_mutex};',body)
            self.assertIn('guest.tile_mode != 0u && guest.read &&',body)
            self.assertIn('!guest.written && !guest.atomic',body)
            lookup=body.index('UploadGen5ImageSnapshot(presenter,')



            admission=body.index('return read_bytes(memory_context, guest.guest_address, data, size);')
            publish=body.index('snapshot.Bytes()')
            self.assertLess(admission,publish)
            self.assertLess(publish,lookup)
            self.assertLess(admission,lookup)
        self.assertIn('native_ps5_layout && guest.tile_mode',compute)
        self.assertIn('draw.native_raster_domain && guest.tile_mode',graphics)
        self.assertIn('!depth_alias',graphics)
        self.assertIn('Gen5ImageUploadCache gen5_image_upload_cache{};',source)
        destroy=execution.block(source,'void DestroyPresenter(')
        self.assertIn('presenter = {};',destroy)
        self.assertIn('diag-ps5-no-image-upload-cache',source)


if __name__ == '__main__': unittest.main()
