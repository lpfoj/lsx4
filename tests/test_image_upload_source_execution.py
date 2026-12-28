"""Execute the real image-source acquisition and post-copy retention boundary."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from tests.test_android_ps5_terminal_exit_execution import method
from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]


class ImageUploadSource(unittest.TestCase):
    def test_actual_source_bounds_alignment_and_last_consumer_retention(self):
        source = (ROOT / 'funnel-arm/src/video_core/buffer_cache/buffer_cache.cpp').read_text(encoding='utf-8')
        acquire = method(source, 'std::pair<Buffer*, u32> BufferCache::ObtainBufferForImage(')
        retain = method(source, 'void BufferCache::RetainImageUploadSource(')
        code = r'''
#include <algorithm>
#include <array>
#include <cstdint>
#include <iostream>
#include <limits>
#include <stdexcept>
#include <utility>
using u8=std::uint8_t;using u32=std::uint32_t;using u64=std::uint64_t;using VAddr=u64;using BufferId=unsigned;
namespace Core{struct MemoryManager{struct SnapshotReadGuard{};};}
constexpr unsigned CACHING_PAGEBITS=14,NULL_BUFFER_ID=0;enum class BufferSyncResult{Ready,Failed};
struct Buffer{u64 capacity=4096;bool zero_copy=false;u32 host_offset=0;u64 handle=77;
 bool IsInBounds(u64 address,u32 n){return address>=0x800000000ull&&address-0x800000000ull<=capacity&&n<=capacity-(address-0x800000000ull);}
 u64 Handle()const{return handle;}u64 SizeBytes()const{return capacity;}u32 Offset(u64)const{return host_offset;}};
struct StreamBuffer:Buffer{std::array<u8,4096>data{};u64 alignment=0,tick=1,retained_tick=0;unsigned commits=0;
 std::pair<u8*,u64>Map(u64 size,u64 align){alignment=align;return {size<=data.size()?data.data():nullptr,0};}
 void Commit(){++commits;}void RetainCurrentAllocation(){retained_tick=tick;}};
struct BufferCache{
 struct Table{unsigned id=0;struct Slot{unsigned buffer_id;};Slot operator[](u64){return {id};}}page_table;
 struct Memory{bool TryCopyBackingMemory(u64,u8*,u32){return true;}void CopySparseMemory(u64,u8*,u32){}}address_space;
 Memory*memory=&address_space;
 struct Instance{u64 alignment=256;u64 StorageMinAlignment(){return alignment;}}instance;
 std::array<Buffer,2>slot_buffers;StreamBuffer staging_buffer;Buffer fallback;
 int mode=0;unsigned obtains=0,zero_copy_image_snapshots=0;bool failed_sync=false;
 u32 returned_offset=0;Core::MemoryManager::SnapshotReadGuard*expected_guard=nullptr;
 Buffer&GetBuffer(unsigned){return fallback;}
 bool IsRegionGpuModified(u64,u32){return mode==5;}
 std::pair<Buffer*,u32>ObtainBuffer(u64,u32,bool,bool,BufferId,bool,bool,bool,Core::MemoryManager::SnapshotReadGuard*g){
  if(g!=expected_guard)throw std::runtime_error("snapshot guard lost");++obtains;
  return {mode==1?&fallback:mode==2?nullptr:&slot_buffers[0],returned_offset};}
 BufferSyncResult SynchronizeBuffer(Buffer&,u64,u32,bool,bool,bool,bool,Core::MemoryManager::SnapshotReadGuard*g){
  if(g!=expected_guard)throw std::runtime_error("direct guard lost");return failed_sync?BufferSyncResult::Failed:BufferSyncResult::Ready;}
 std::pair<Buffer*,u32>ObtainBufferForImage(VAddr,u32,Core::MemoryManager::SnapshotReadGuard*);
 void RetainImageUploadSource(const Buffer*);
};
ACQUIRE
RETAIN
void require(bool b,const char*m){if(!b)throw std::runtime_error(m);}
int main(){try{
 Core::MemoryManager::SnapshotReadGuard guard;
 for(int mode:{0,1,2,5}){
  BufferCache c;c.mode=mode;c.expected_guard=&guard;auto r=c.ObtainBufferForImage(0x800000000,64,&guard);
  require((r.first!=nullptr)==(mode==0||mode==5),"safe source/fallback normalization changed");
 }
 for(auto pair:{std::pair<u32,u32>{32,64},{4090,64},{0,4097}}){BufferCache c;c.expected_guard=&guard;c.returned_offset=pair.first;
  c.slot_buffers[0].capacity=pair.first==32?40:4096;
  require(!c.ObtainBufferForImage(0x800000000,pair.second,&guard).first,"clamped/short source accepted");}
 {BufferCache c;c.expected_guard=&guard;
  require(!c.ObtainBufferForImage(~u64{0}-4,64,&guard).first&&!c.ObtainBufferForImage(0x800000000,0,&guard).first,"wrapped/empty source accepted");
  require(c.obtains==0,"invalid range reached native acquisition");}
 {BufferCache c;c.expected_guard=&guard;c.page_table.id=1;c.slot_buffers[1].zero_copy=true;
  auto r=c.ObtainBufferForImage(0x800000000,64,&guard);require(r.first==&c.staging_buffer&&c.staging_buffer.commits==1,"zero-copy snapshot changed");
  require(c.staging_buffer.alignment==256,"detile SSBO source alignment not honored");
  c.staging_buffer.tick=2; // Consumer was recorded after preparation submitted tick1.
  c.RetainImageUploadSource(r.first);require(c.staging_buffer.retained_tick==2,"source retained at preparation rather than final-copy tick");
  c.staging_buffer.retained_tick=0;c.RetainImageUploadSource(&c.slot_buffers[1]);require(c.staging_buffer.retained_tick==0,"canonical image source gained a ring wait");
  c.failed_sync=true;require(!c.ObtainBufferForImage(0x800000000,64,&guard).first,"failed direct snapshot became success");
 }
 std::cout<<"PASS image source: exact capacity, overflow, original snapshot guard, negotiated alignment, final-consumer retention\n";return 0;
}catch(const std::exception&e){std::cerr<<e.what();return 1;}}
'''.replace('ACQUIRE', acquire).replace('RETAIN', retain)
        with tempfile.TemporaryDirectory(prefix='lsx4-image-source-') as raw:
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

    def test_real_call_sites_retain_only_after_recording_consumers(self):
        cache = (ROOT / 'funnel-arm/src/video_core/texture_cache/texture_cache.cpp').read_text(encoding='utf-8')
        self.assertLess(cache.index('image.Upload(image_copies, detile.buffer, detile.offset);'),
                        cache.index('buffer_cache.RetainImageUploadSource(in_buffer);'))
        tile = (ROOT / 'funnel-arm/src/video_core/texture_cache/tile_manager.cpp').read_text(encoding='utf-8')
        detile = method(tile, 'TileManager::Result TileManager::DetileImage(')
        self.assertLess(detile.index('primary_cmdbuf.executeCommands(cmdbuf);'),
                        detile.index('stream_buffer.RetainCurrentAllocation();'))


if __name__ == '__main__':
    unittest.main()
