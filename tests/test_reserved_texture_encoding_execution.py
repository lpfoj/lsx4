"""Reserved T# fields must not reach format tables; defined fields are unchanged."""
from pathlib import Path
import re
import unittest
from test_exact_snapshot_retry_execution import ExactSnapshotRetry, block

ROOT = Path(__file__).resolve().parents[1]


class ReservedTextureEncoding(unittest.TestCase):
    execute = ExactSnapshotRetry.execute

    def test_production_validator_and_normalizer(self):
        gpu = (ROOT / 'funnel-arm/src/video_core/amdgpu/resource.h').read_text()
        shader = (ROOT / 'funnel-arm/src/shader_recompiler/resource.h').read_text()
        formats = (ROOT / 'funnel-arm/src/video_core/amdgpu/pixel_format.h').read_text()
        tiling = (ROOT / 'funnel-arm/src/video_core/amdgpu/tiling.h').read_text()
        ranges = (ROOT / 'funnel-arm/src/video_core/guest_gpu_range.h').read_text()


        enums = {}
        for name in ('DataFormat', 'NumberFormat', 'CompSwizzle'):
            enum = block(formats, 'enum class ' + name)
            enums[name] = ','.join(re.findall(r'= (\d+)', enum))
        enums['TileMode'] = ','.join(re.findall(r'= (\d+)', block(tiling, 'enum class TileMode')))
        validate = block(gpu, '    bool HasValidTextureEncoding() const')
        get_sharp = block(shader[shader.index('struct ImageResource'):],
                          '    constexpr AmdGpu::Image GetSharp(')
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <set>
using u32=uint32_t; using u64=uint64_t; using VAddr=u64;
''' + block(ranges, 'namespace VideoCore') + r'''
struct u128 {uint64_t v[2];};
#define LOG_DEBUG(...)
namespace AmdGpu {
enum class DataFormat {Format16=2,Format32=4,RGBA=10};
struct Image {
 u64 data_format=10,num_format=0,dst_sel_x=4,dst_sel_y=5,dst_sel_z=6,dst_sel_w=7;
 u64 base_address=123,type=9,width=4,pitch=4,tiling_index=13;
 bool Valid() const {return (type&8)!=0;}
 VAddr Address() const {return base_address<<8;}
 DataFormat GetDataFmt() const {return DataFormat(data_format);}
 static Image Null(bool depth) {Image x; x.base_address=0; x.data_format=depth?4:10; return x;}
''' + validate + r'''
}; }
unsigned reports=0;
void ReportReservedImageEncoding(u64 hash,u32 index,const AmdGpu::Image&) {
 assert(hash==1234 && index==16); ++reports;
}
unsigned address_reports=0;
void ReportUntrackableImageAddress(u64 hash,u32 index,VAddr address) {
 assert(hash==1234 && index==16 && address>=(1ull<<40)); ++address_reports;
}
struct Info {
 u64 pgm_hash=1234; AmdGpu::Image image;
 template<class T> T ReadUdSharp(u32 index) const {
  assert(index==16); T t{}; std::memcpy(&t,&image,sizeof(T)); return t;
 }
};
struct Resource {
 bool is_depth=false,is_r128=false; u32 sharp_idx=16;
''' + get_sharp + r'''
};
int main() {
 const std::set<u64> formats{''' + enums['DataFormat'] + r'''};
 const std::set<u64> numbers{''' + enums['NumberFormat'] + r'''};
 const std::set<u64> selectors{''' + enums['CompSwizzle'] + r'''};
 const std::set<u64> tiles{''' + enums['TileMode'] + r'''};
 Resource resource; Info info;
 const std::array<u64 AmdGpu::Image::*,4> lanes{&AmdGpu::Image::dst_sel_x,
  &AmdGpu::Image::dst_sel_y,&AmdGpu::Image::dst_sel_z,&AmdGpu::Image::dst_sel_w};
 for(u64 fmt=0;fmt<64;++fmt) for(u64 num=0;num<16;++num)
 for(u64 selector=0;selector<8;++selector) for(unsigned lane=0;lane<4;++lane)
 for(u64 tile=0;tile<32;++tile) {
  info.image=AmdGpu::Image{}; info.image.data_format=fmt; info.image.num_format=num;
  info.image.*lanes[lane]=selector;
  info.image.tiling_index=tile;
  const auto before=info.image;
  const bool valid=formats.count(fmt) && numbers.count(num) &&
                   selectors.count(selector) && tiles.count(tile);
  assert(info.image.HasValidTextureEncoding()==valid);
  const unsigned old_reports=reports;
  auto result=resource.GetSharp(info);
  assert(std::memcmp(&info.image,&before,sizeof(before))==0);
  assert(reports==old_reports+(valid?0:1));
  if(valid) assert(std::memcmp(&result,&before,sizeof(before))==0);
  else assert(result.base_address==0 && result.HasValidTextureEncoding());
 }
 info.image=AmdGpu::Image{}; info.image.dst_sel_x=2;
 resource.is_depth=true; auto depth=resource.GetSharp(info);
 assert(depth.base_address==0 && depth.GetDataFmt()==AmdGpu::DataFormat::Format32);
 // No guest type bypass or host-format support test is introduced.
 info.image=AmdGpu::Image{}; info.image.type=0; unsigned old_reports=reports;
 assert(resource.GetSharp(info).base_address==0 && reports==old_reports);
 // The crash span's base and all upper address bits must not alias a valid
 // low address. Valid addresses, including the last 256-byte block, survive.
 resource.is_depth=false;
 for(u64 base : {0ull,1ull,0x1680000ull,0xffffffffull,0x100000000ull,
                0x1680000000ull,0x3fffffffffull}) {
  info.image=AmdGpu::Image{}; info.image.base_address=base;
  const auto before=info.image; const auto old_address_reports=address_reports;
  const bool valid=base<0x100000000ull;
  auto result=resource.GetSharp(info);
  assert(std::memcmp(&info.image,&before,sizeof(before))==0);
  assert(address_reports==old_address_reports+(valid?0:1));
  if(valid) assert(std::memcmp(&result,&before,sizeof(before))==0);
  else assert(result.base_address==0 && result.HasValidTextureEncoding());
 }
 constexpr u64 limit=1ull<<40;
 assert(VideoCore::GuestGpuAddressBits==40);
 assert(VideoCore::IsGuestGpuRange(0,limit));
 assert(VideoCore::IsGuestGpuRange(limit-1,1));
 assert(!VideoCore::IsGuestGpuRange(0,0));
 assert(!VideoCore::IsGuestGpuRange(limit-1,2));
 assert(!VideoCore::IsGuestGpuRange(limit,1));
 assert(!VideoCore::IsGuestGpuRange(~0ull,2));
 assert(!VideoCore::IsGuestGpuRange(1,~0ull));
 for(u64 start=0;start<limit;start+=0x13579bdfull) {
  assert(VideoCore::IsGuestGpuRange(start,limit-start));
  assert(!VideoCore::IsGuestGpuRange(start,limit-start+1));
 }
}
''')

    def test_complete_span_gate_precedes_publication(self):
        cache = (ROOT / 'funnel-arm/src/video_core/texture_cache/texture_cache.cpp').read_text()
        find = block(cache, 'ImageId TextureCache::FindImage(ImageDesc& desc, bool exact_fmt)')
        check = find.index('!IsGuestGpuRange(info.guest_address, info.guest_size)')
        for later in ('scheduler.FlushPendingBufferTransfersForRange',
                      'std::unique_lock lock{mutex}', 'slot_images.insert', 'RegisterImage'):
            self.assertLess(check, find.index(later))
        self.assertIn('return GetNullImage(info.pixel_format);', find[check:])
        pages = (ROOT / 'funnel-arm/src/video_core/page_manager.cpp').read_text()
        self.assertIn('ADDRESS_BITS = GuestGpuAddressBits;', pages)
        self.assertIn('NUM_ADDRESS_PAGES = 1ULL << (ADDRESS_BITS - PAGE_BITS);', pages)


if __name__ == '__main__':
    unittest.main()
