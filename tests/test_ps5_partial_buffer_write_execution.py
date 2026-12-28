"""Execute actual PS5 buffer uploads; write-only does not mean discard."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'


class PartialBufferWrite(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_graphics_upload_preserves_untouched_records_and_rejects_bad_reads(self):
        upload = execution.block(SOURCE.read_text(), '    const auto create_guest_buffers =') + ';'
        header = (ROOT / 'src/executor/ps5_desktop/gen5_null_buffer.h').as_posix()
        self.execute('#include "' + header + '"\n' + r'''
#include <array>
#include <atomic>
#include <cassert>
#include <cstring>
#include <vector>
using namespace Lsx4::Ps5Desktop;
constexpr unsigned VK_BUFFER_USAGE_STORAGE_BUFFER_BIT=1, ANDROID_LOG_WARN=1;
template<class... T> void __android_log_print(T...) {}
struct NativeBuffer { std::array<uint8_t,32> bytes{}; void* map{}; };
int main(){
 std::array<uint8_t,32> guest_memory{};
 for(size_t i=0;i<guest_memory.size();++i)guest_memory[i]=uint8_t(i+1);
 bool readable=true; unsigned reads=0;
 void* memory_context=&guest_memory;
 auto create_buffer=[](NativeBuffer& host,auto size,auto,const void*){
  assert(size==32);host.bytes.fill(0);host.map=host.bytes.data();return true;};
 auto read_bytes=[&](void* context,uint64_t address,void* output,size_t size){
  ++reads;assert(context==memory_context);assert(address==0x1000 && size==32);
  if(!readable)return false;
  std::memcpy(output,guest_memory.data(),size);return true;};
''' + upload + r'''
 Gen5ComputeProgramInfo p; p.buffers.resize(1);
 auto& b=p.buffers[0];b.guest_address=0x1000;b.byte_count=32;
 std::vector<NativeBuffer> buffers(1);
 // Read-only, read/write, write-only, atomic-only: all must see a snapshot.
 for(unsigned mask=1;mask<8;++mask){
  b.read=mask&1;b.written=mask&2;b.atomic=mask&4;
  auto count=reads;assert(create_guest_buffers("ps",p,buffers));assert(reads==count+1);
  assert(buffers[0].bytes==guest_memory);
  if(b.written||b.atomic){
   buffers[0].bytes[7]=0; // A zero store must not be confused with 'unchanged'.
   buffers[0].bytes[19]=0xfe;
   auto published=buffers[0].bytes;
   for(size_t i=0;i<32;++i)assert(published[i]==(i==7?0:i==19?0xfe:guest_memory[i]));
  }
 }
 b.read=false;b.written=true;b.atomic=false;readable=false;
 assert(!create_guest_buffers("vs",p,buffers)); // no zero fallback on denied span
 readable=true;b.guest_address=0;
 assert(!create_guest_buffers("ps",p,buffers));
 b.written=false;b.read=true;b.descriptor_dword_count=4;
 auto count=reads;assert(create_guest_buffers("ps",p,buffers));assert(reads==count);
 for(auto byte:buffers[0].bytes)assert(byte==0); // exact all-zero read-only sharp
 b.atomic=true;assert(!create_guest_buffers("ps",p,buffers));
 b.atomic=false;b.guest_address=0x1000;b.byte_count=0x10000001;
 assert(!create_guest_buffers("ps",p,buffers));
}
''')

    def test_all_three_dispatch_routes_preserve_before_gpu_and_publish_after_retirement(self):
        source = SOURCE.read_text()
        buffers = execution.block(source, 'bool ExecuteVulkanGen5ComputeBuffers(')
        self.assertIn('else if ((read || written) &&', buffers)
        self.assertIn('buffer.read || buffer.atomic,\n                buffer.written || buffer.atomic, nullptr)', buffers)
        images = execution.block(source, 'bool ExecuteVulkanGen5ComputeImages(')
        graphics = execution.block(source, 'bool ExecuteVulkanGen5Graphics(')
        for function in (images, graphics):
            self.assertIn('(guest.read || guest.written || guest.atomic)', function)
        for function in (buffers, images, graphics):
            retired = function.index('result = SubmitCommandBuffersAndRetire(')
            self.assertIn('if (result != VK_SUCCESS)', function[retired:])
            self.assertNotIn('write_bytes(', function[:retired])
            self.assertIn('write_bytes(', function[retired:])


if __name__ == '__main__':
    unittest.main()
