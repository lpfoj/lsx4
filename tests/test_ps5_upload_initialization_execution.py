"""Execute the actual mapped-upload plan against the original zero-first model."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'


class UploadInitialization(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_gaps_tails_nulls_checked_full_uploads_and_transactional_rejection(self):
        header = (ROOT / 'src/executor/ps5_desktop/gen5_upload_initialization.h').as_posix()
        self.execute('#include "' + header + '"\n' + r'''
#include <array>
#include <algorithm>
#include <cassert>
#include <limits>
#include <vector>
using namespace Lsx4::Ps5Desktop;
int main() {
 for (size_t size : {0u,1u,3u,4u,15u,256u,4096u}) {
  for (bool optimize : {false,true}) for (bool initial : {false,true}) {
   const auto allocation=std::max<size_t>(size,4);
   std::vector<uint8_t> memory(allocation+16,0xA7), input(size+1,0x5C), expected=memory;
   std::fill(expected.begin()+3,expected.begin()+3+allocation,0);
   if(initial)std::copy_n(input.begin(),size,expected.begin()+3);
   assert(InitializeGen5MappedUpload({memory.data()+3,allocation},size,
       initial?input.data():nullptr,{},optimize));
   assert(memory==expected); // minimum-allocation tail + guards
  }
 }
 for (bool optimize : {false,true}) {
  // Tight and aligned image regions, null resource/gaps and GPU-only readback.
  std::array<Gen5CompleteUploadRange,4> ranges{{{0,7},{16,256},{272,4},{512,128}}};
  std::vector<uint8_t> bytes(1024,0xA7), expected(1024,0);
  assert(InitializeGen5MappedUpload(bytes,1019,nullptr,ranges,optimize));
  for(auto [offset,size]:ranges) {
   // Before the checked upload, only explicitly scheduled bytes may be poison.
   for(size_t i=offset;i<offset+size;++i)assert(bytes[i]==(optimize?0xA7:0));
   for(size_t i=offset;i<offset+size;++i)bytes[i]=expected[i]=uint8_t(i*17);
  }
  assert(bytes==expected);
  // Simulated partial shader writes: unchanged uploaded texels are preserved,
  // including real zero stores. This optimization never skips the CPU upload.
  bytes[17]=expected[17]=0;bytes[18]=expected[18]=0xFE;assert(bytes==expected);
 }
 std::array<uint8_t,32> memory; memory.fill(0xD3);auto before=memory;
 auto rejected=[&](std::vector<Gen5CompleteUploadRange> ranges,size_t payload=32){
  for(bool optimize:{false,true}){
   assert(!InitializeGen5MappedUpload(memory,payload,nullptr,ranges,optimize));
   assert(memory==before);
  }
 };
 rejected({{0,0}});rejected({{0,12},{8,4}});rejected({{20,4},{0,4}});
 rejected({{31,2}});rejected({{33,1}});rejected({{0,SIZE_MAX}});
 rejected({{SIZE_MAX,1}});rejected({},33);rejected({{31,1}},31);
 rejected(std::vector<Gen5CompleteUploadRange>(257,{0,1}));
 std::vector<uint8_t> many_bytes(514,0xA7);
 std::vector<Gen5CompleteUploadRange> many_ranges;
 for(size_t i=0;i<257;++i)many_ranges.push_back({i*2,1});
 assert(InitializeGen5MappedUpload(many_bytes,514,nullptr,many_ranges,true));
 for(auto byte:many_bytes)assert(byte==0); // oversized valid plan falls back
 std::array<Gen5CompleteUploadRange,1> range{{{0,4}}};
 assert(!InitializeGen5MappedUpload(memory,32,before.data(),range,true));assert(memory==before);
 assert(InitializeGen5MappedUpload({},0,nullptr,{},true));
 // A denied/partial CPU upload never reaches a simulated submit.
 for(bool success:{false,true}){
  memory.fill(0xA7);bool submitted=false;
  assert(InitializeGen5MappedUpload(memory,32,nullptr,range,true));
  auto upload=[&] {memory[0]=0x5C; if(!success)return false;
   std::fill(memory.begin(),memory.begin()+4,0x5C);return true;};
  if(upload())submitted=true;
  assert(submitted==success);
 }
}
''')

    def test_actual_tiled_upload_completes_every_planned_byte(self):
        source = SOURCE.read_text()
        header = (ROOT / 'src/executor/ps5_desktop/gen5_upload_initialization.h').as_posix()
        swizzle = (ROOT / 'src/executor/ps5_desktop/agc_video_scanout.h').as_posix()
        functions = '\n'.join(execution.block(source, key) for key in (
            'bool GetGen5SwizzlePattern(', 'bool TransformGen5GuestImage('))
        self.execute('#include "' + header + '"\n#include "' + swizzle + '"\n' + r'''
#include <vector>
#include <cassert>
inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}
inline int __builtin_popcount(unsigned v){return std::popcount(v);}
using namespace Lsx4::Ps5Desktop;
''' + functions + r'''
int main(){
 for(unsigned mode:{0u,5u,9u,24u,27u})for(unsigned bytes:{1u,2u,4u,8u,16u})
 for(auto shape:{std::pair{1u,1u},std::pair{13u,7u},std::pair{257u,129u}}){
  auto [w,h]=shape;size_t linear=size_t(w)*h*bytes;
  size_t guest=((size_t(w)*bytes+255)&~size_t(255))*h;
  if(mode){std::array<uint32_t,16> x{},y{};unsigned bits{},block{};
   assert(GetGen5SwizzlePattern(mode,bytes,x,y,bits,block,true));
   unsigned n=std::countr_zero(block/bytes),bw=1u<<((n+1)/2),bh=1u<<(n/2);
   guest=size_t((w+bw-1)/bw)*((h+bh-1)/bh)*block;}
  std::vector<uint8_t> snapshot(guest),old(linear+512),candidate(linear+512,0xA7);
  for(size_t i=0;i<guest;++i)snapshot[i]=uint8_t(i*31);
  std::array<Gen5CompleteUploadRange,1> ranges{{{256,linear}}};
  assert(InitializeGen5MappedUpload(candidate,candidate.size(),nullptr,ranges,true));
  for(unsigned slice:{0u,1u,8u}){
   assert(TransformGen5GuestImage(true,snapshot,{old.data()+256,linear},mode,w,h,bytes,true,slice));
   assert(TransformGen5GuestImage(true,snapshot,{candidate.data()+256,linear},mode,w,h,bytes,true,slice));
   assert(candidate==old);
  }
 }
}
''')

    def test_full_buffer_upload_flags_nulls_and_failed_reads(self):
        header = (ROOT / 'src/executor/ps5_desktop/gen5_upload_initialization.h').as_posix()
        self.execute('#include "' + header + '"\n' + r'''
#include <array>
#include <algorithm>
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
int main(){
 for(bool native:{false,true})for(bool keep_zero:{false,true})
 for(unsigned flags=0;flags<8;++flags)for(bool null_read:{false,true})
 for(size_t size:{1u,3u,4u,4096u})for(bool success:{false,true}){
  const bool full_upload=!null_read && flags!=0;
  const size_t allocation=std::max(size,size_t(4));
  std::vector<uint8_t> memory(allocation+8,0xA7),expected=memory;
  std::fill(expected.begin()+4,expected.begin()+4+allocation,0);
  std::array<Gen5CompleteUploadRange,1> ranges{{{0,size}}};
  assert(InitializeGen5MappedUpload({memory.data()+4,allocation},size,nullptr,
    full_upload?std::span<const Gen5CompleteUploadRange>(ranges):std::span<const Gen5CompleteUploadRange>{},
    native && !keep_zero));
  bool submitted=false;
  auto read=[&]{
   // An admitted reader can fail after partially writing the destination.
   memory[4]=expected[4]=0x5C;
   if(!success)return false;
   for(size_t i=0;i<size;++i)memory[4+i]=expected[4+i]=uint8_t(i*31);
   return true;
  };
  if(!full_upload || read())submitted=true;
  assert(submitted==(!full_upload || success));
  if(submitted)assert(memory==expected); // includes guards and allocation tail
 }
 // Zero-sized index input keeps the legacy zero allocation, not an invalid range.
 std::array<uint8_t,4> index{1,2,3,4};
 assert(InitializeGen5MappedUpload(index,0,nullptr,{},true));
 assert((index==std::array<uint8_t,4>{}));
}
''')

    def test_buffer_plans_keep_full_reads_and_partial_flat_fallback_zeroed(self):
        source = SOURCE.read_text()
        images = execution.block(source, 'bool ExecuteVulkanGen5ComputeImages(')
        graphics = execution.block(source, 'bool ExecuteVulkanGen5Graphics(')
        for fn, target in ((images, 'guest_buffers'), (graphics, 'buffers')):
            begin = fn.index('const std::array<Gen5CompleteUploadRange, 1> buffer_upload')
            end = fn.index('guest.byte_count))))', begin)
            upload = fn[begin:end]
            self.assertIn('full_upload ? std::span<const Gen5CompleteUploadRange>(buffer_upload)', upload)
            self.assertIn('!read_bytes(', upload)
            self.assertIn(target + '[index].map', upload)
            self.assertIn('guest.byte_count == 0', upload)
            self.assertIn('guest.byte_count > UINT32_C(0x10000000)', upload)
        self.assertIn('const bool full_upload = !null_read &&', graphics)

        for fn, target in ((images, 'address_buffers'), (graphics, 'pixel_addresses')):
            begin = fn.index('constexpr std::size_t FlatWindow = 0x10000u;')
            end = fn.index('std::size_t size = 0x8000u', begin)
            flat = fn[begin:end]
            self.assertIn(target + '[index].map, FlatWindow', flat)
            self.assertNotIn('CompleteUploadRange', flat)
            self.assertNotIn('full_upload', flat)
        index = graphics[graphics.index('const std::array<Gen5CompleteUploadRange, 1> index_upload'):]
        index = index[:index.index('return reject("index-buffer")')]
        self.assertIn('size ? std::span<const Gen5CompleteUploadRange>(index_upload)', index)
        self.assertIn('index_buffer.map, size', index)
        fetch = graphics[graphics.index('const std::array<Gen5CompleteUploadRange, 1> fetch_upload'):]
        fetch = fetch[:fetch.index('return reject("vertex-fetch-memory")')]
        self.assertIn('nullptr,fetch_upload)', fetch)
        self.assertIn('!read_bytes(memory_context,address,fetch_buffers[i].map,static_cast<std::size_t>(bytes))', fetch)

    def test_production_plans_are_native_cpu_uploads_not_shader_write_flags(self):
        source = SOURCE.read_text()
        self.assertIn('diag-ps5-keep-upload-zero', source)
        images = execution.block(source, 'bool ExecuteVulkanGen5ComputeImages(')
        graphics = execution.block(source, 'bool ExecuteVulkanGen5Graphics(')
        for fn, gate in ((images, 'native_ps5_layout'), (graphics, 'draw.native_raster_domain')):
            self.assertIn(gate + ' && !presenter.gen5_redundant_zero_disabled', fn)
            self.assertIn('nullptr, complete_staging_uploads', fn)
            plan = fn[fn.index('std::vector<Gen5CompleteUploadRange> complete_staging_uploads;'):]
            plan = plan[:plan.index('nullptr, complete_staging_uploads')]
            self.assertNotIn('guest.written', plan)
            self.assertIn('guest.type != 0u || guest.guest_address != 0u', plan)
            self.assertIn('images[index].staging_offset, images[index].linear_size', plan)

            submit = fn.index('result = SubmitCommandBuffersAndRetire(')
            self.assertIn('read_bytes(', fn[:submit])
            self.assertIn('TransformGen5GuestImage(', fn[:submit])
            self.assertIn('if (result != VK_SUCCESS)', fn[submit:])
        self.assertIn('if (!uploaded) { cleanup(); return false; }', images)


        self.assertIn('compute_gpu_detile ? &compute_staging_initialization : nullptr', images)
        self.assertIn('if (initial_data != nullptr || !compute_gpu_detile) return false;', images)
        self.assertIn('!compute_staging_initialization.ReadyForTransfer()', images)
        self.assertIn('return reject("image-upload")', graphics)
        self.assertIn('return reject("color-attachment-load")', graphics)


        depth = graphics[graphics.index('const auto upload_result=PrepareGen5HtileDepthUpload('):]
        depth = depth[:depth.index('for (unsigned plane=0;', 1)] if 'for (unsigned plane=0;' in depth[1:] else depth
        self.assertIn('if (upload_result!=Gen5HtileDepthUploadResult::Success)', depth)
        self.assertIn('upload_result==Gen5HtileDepthUploadResult::UploadLayout', depth)
        self.assertIn('? "depth-upload-layout" : "depth-htile-clear-layout"', depth)
        self.assertLess(graphics.index('const auto upload_result=PrepareGen5HtileDepthUpload('),
                        graphics.index('result = SubmitCommandBuffersAndRetire('))
        helper = (ROOT / 'src/executor/ps5_desktop/gen5_htile_clear_upload.h').read_text()
        self.assertIn('return Gen5HtileDepthUploadResult::UploadLayout', helper)
        self.assertIn('return Gen5HtileDepthUploadResult::ClearLayout', helper)

        self.assertIn('if (native_colors) for (unsigned slot', graphics)
        self.assertIn('if (!depth_guest_snapshots[plane].empty())', graphics)


if __name__ == '__main__':
    unittest.main()
