"""Execute production index preparation with wrapped spans and failed snapshots."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from tests.test_android_ps5_terminal_exit_execution import method
from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
BUFFER = ROOT / 'funnel-arm/src/video_core/buffer_cache'


class IndexRange(unittest.TestCase):
    def test_actual_preparation_never_binds_wrapped_or_fallback_storage(self):
        source = (BUFFER / 'buffer_cache.cpp').read_text(encoding='utf-8')
        header = (BUFFER / 'buffer_cache.h').read_text(encoding='utf-8')
        prepared = method(header, 'struct PreparedIndexBuffer') + ';'
        prepare = method(source, 'BufferCache::PreparedIndexBuffer BufferCache::PrepareIndexBuffer(')
        bind = method(source, 'void BufferCache::BindPreparedIndexBuffer(')
        helper = method(source, 'static bool BuildIndexByteRange(') if 'static bool BuildIndexByteRange(' in source else ''
        code = r'''
#include <array>
#include <atomic>
#include <algorithm>
#include <cstdint>
#include <iostream>
#include <limits>
#include <optional>
#include <stdexcept>
#include <utility>
#include <vector>
using u32=std::uint32_t;using u64=std::uint64_t;using u16=std::uint16_t;using VAddr=u64;
#define LOG_WARNING(...)
namespace vk{using Buffer=u64;using DeviceSize=u64;enum class IndexType{eUint16,eUint32};
 enum class AccessFlagBits2{eIndexRead};enum class PipelineStageFlagBits2{eIndexInput};struct BufferMemoryBarrier2{};}
namespace boost::container{template<class T,unsigned N>using small_vector=std::vector<T>;}
namespace AmdGpu{enum class IndexType{Index16,Index32};}
struct Command{unsigned*binds;void bindIndexBuffer(vk::Buffer,u64,vk::IndexType)const{++*binds;}};
struct Scheduler{unsigned requests=0,binds=0;Command CommandBuffer(){++requests;return {&binds};}void MarkIndexBufferBind(){}};
struct Gpu{struct Regs{struct Type{AmdGpu::IndexType index_type=AmdGpu::IndexType::Index32;}index_buffer_type;
 struct Base{u64 value=0;template<class T>T Address()const{return T(value);}}index_base_address;
 u32 num_indices=0;}regs;};
struct Buffer{u64 handle=77;u64 bytes=4096;
 vk::Buffer Handle()const{return handle;}u64 SizeBytes()const{return bytes;}
 std::optional<vk::BufferMemoryBarrier2>GetBarrier(vk::AccessFlagBits2,vk::PipelineStageFlagBits2){return vk::BufferMemoryBarrier2{};}};
enum class ReadOnlyBufferUsage{Index};constexpr unsigned NULL_BUFFER_ID=0;
HELPER
struct BufferCache{
 PREPARED
 Gpu gpu;Gpu*liverpool=&gpu;Buffer real_buffer,empty_buffer{9,16};
 Scheduler scheduler;
 unsigned obtains=0;u64 requested_address=0;u32 requested_size=0;int failure=0;bool modified=false;u32 host_offset=0;
 struct Memory{u64 mapped=4096;u64 ClampRangeSize(u64,u64 size){return std::min(size,mapped);}}address_space;
 Memory*memory=&address_space;
 std::pair<Buffer*,u32>ObtainReadOnlyBuffer(u64 address,u32 size,ReadOnlyBufferUsage){
  ++obtains;requested_address=address;requested_size=size;
  return {failure==1?nullptr:failure==2?&empty_buffer:&real_buffer,host_offset};}
 Buffer&GetBuffer(unsigned){return empty_buffer;}
 bool IsRegionGpuModified(u64,u32){return modified;}
 PreparedIndexBuffer PrepareIndexBuffer(u32,boost::container::small_vector<vk::BufferMemoryBarrier2,16>&,bool=false,u64=0,bool=false);
 void BindPreparedIndexBuffer(const PreparedIndexBuffer&);
};
PREPARE
BIND
void require(bool b,const char*m){if(!b)throw std::runtime_error(m);}
int main(){try{
 boost::container::small_vector<vk::BufferMemoryBarrier2,16>barriers;
 {BufferCache c;c.BindPreparedIndexBuffer({});require(c.scheduler.requests==0,"invalid binding entered Vulkan");}
 {BufferCache c;c.gpu.regs.index_base_address.value=0x800000000;c.gpu.regs.num_indices=0x40000001u;
  auto p=c.PrepareIndexBuffer(0,barriers);require(p.buffer==0&&c.obtains==0,"32-bit byte-size overflow accepted");}
 for(auto type:{AmdGpu::IndexType::Index16,AmdGpu::IndexType::Index32}){
  const u32 width=type==AmdGpu::IndexType::Index16?2u:4u;
  for(u32 offset:{0u,1u,1234u,0x80000000u,0xffffffffu}){
   BufferCache c;c.gpu.regs.index_buffer_type.index_type=type;c.gpu.regs.index_base_address.value=0x800000000;
   c.gpu.regs.num_indices=12;c.host_offset=4;c.modified=true;
   auto p=c.PrepareIndexBuffer(offset,barriers);
   require(p.buffer==77&&p.offset==4,"valid index storage changed");
   require(c.requested_address==0x800000000ull+u64(offset)*width,"index offset truncated to32 bits");
   require(c.requested_size==12*width,"index byte count changed");
   c.BindPreparedIndexBuffer(p);require(c.scheduler.binds==1,"valid index binding was dropped");
  }
 }
 for(int failed:{1,2}){BufferCache c;c.failure=failed;c.gpu.regs.index_base_address.value=0x800000000;c.gpu.regs.num_indices=100;
  auto p=c.PrepareIndexBuffer(0,barriers);require(p.buffer==0,"failed snapshot/tiny fallback became an index buffer");}
 {BufferCache c;c.gpu.regs.index_base_address.value=0x800000000;c.gpu.regs.num_indices=0xffffffffu;
  auto p=c.PrepareIndexBuffer(0,barriers,false,0,true);
  require(p.buffer==77&&c.requested_size==4096,"large valid indirect binding limit was treated as a direct draw");}
 for(u64 base:{0xffffffffffffffffull,0xfffffffffffffffeull,0xfffffffffffffffcull}){
  BufferCache c;c.gpu.regs.index_base_address.value=base;c.gpu.regs.num_indices=12;
  auto p=c.PrepareIndexBuffer(1,barriers);require(p.buffer==0&&c.obtains==0,"wrapped guest address accepted");}
 {BufferCache c;c.gpu.regs.index_base_address.value=0x800000000;c.gpu.regs.num_indices=20;c.host_offset=2;
  auto p=c.PrepareIndexBuffer(0,barriers);require(p.buffer==0,"misaligned host offset accepted");}
 {BufferCache c;c.gpu.regs.index_base_address.value=0x800000000;c.gpu.regs.num_indices=20;c.host_offset=4096-4;
  auto p=c.PrepareIndexBuffer(0,barriers);require(p.buffer==0,"host buffer extent exceeded");}
 std::cout<<"PASS overflow, wide offsets, null/fallback snapshots, host span/alignment; valid16/32-bit buffers unchanged\n";return 0;
}catch(const std::exception&e){std::cerr<<e.what();return 1;}}
'''.replace('HELPER', helper).replace('PREPARED', prepared).replace('PREPARE', prepare).replace('BIND', bind)
        with tempfile.TemporaryDirectory(prefix='lsx4-index-range-') as raw:
            work = Path(raw)
            cpp, exe = work / 'test.cpp', work / ('test.exe' if os.name == 'nt' else 'test')
            cpp.write_text(code, encoding='utf-8')
            compiler, env, msvc = compiler_command()
            args = compiler + [str(cpp)]
            args += ['/Fe:' + str(exe), '/Fo:' + str(work / 'test.obj')] if msvc else ['-o', str(exe)]
            result = subprocess.run(args, cwd=work, env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            print(result.stdout.strip())

    def test_both_direct_and_indirect_callers_stop_before_invalid_draw(self):
        source = (ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_rasterizer.cpp').read_text(encoding='utf-8')
        for signature in ('void Rasterizer::Draw(', 'void Rasterizer::DrawIndirect('):
            body = method(source, signature)
            preparation = body.index('buffer_cache.PrepareIndexBuffer(')
            guard = body.index('if (!prepared_index_buffer.valid)', preparation)
            bind = body.index('buffer_cache.BindPreparedIndexBuffer(', guard)
            self.assertLess(guard, bind)
            rejection = method(body, 'if (!prepared_index_buffer.valid)')
            self.assertIn('geometry_upload_batch.Flush();', rejection)
            self.assertIn('RetireReadOnlyDescriptorSnapshotBatch', rejection)
            self.assertIn('return;', rejection)
        self.assertIn('PrepareIndexBuffer(0, buffer_barriers, false, 0, true)', source)


if __name__ == '__main__':
    unittest.main()
