"""Execute the production reservation lambda with deterministic allocator doubles."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]

class UploadReservationTransition(unittest.TestCase):
    def test_ring_to_dedicated_transition_and_baseline_witness(self):
        text = (ROOT / 'funnel-arm/src/video_core/buffer_cache/buffer_cache.cpp').read_text(encoding='utf-8')
        function = 'const auto reserve_upload_storage =' + text.split(
            'const auto reserve_upload_storage =', 1)[1].split('\n    };', 1)[0] + '\n    };'
        prefix = r'''
#define __ANDROID__ 1
#include <cassert>
#include <cstdint>
#include <memory>
#include <span>
#include <utility>
using u8=uint8_t; using u64=uint64_t;
namespace vk {using Buffer=uint64_t; enum class BufferUsageFlagBits {eTransferSrc};}
constexpr vk::Buffer VK_NULL_HANDLE=0;
enum class MemoryUsage {Upload};
struct Buffer {
  u8 data[512]{};
  std::span<u8> mapped_data{data};
  Buffer(std::nothrow_t,int,int,MemoryUsage,int,vk::BufferUsageFlagBits,u64) {}
  bool IsValid() const {return true;}
  vk::Buffer Handle() const {return 2;}
};
struct Ring {
  u8 data[512]{};
  std::pair<u8*,u64> Map(u64 size,int,bool) {
    return size<=64 ? std::pair<u8*,u64>{data+99,99} : std::pair<u8*,u64>{nullptr,0};
  }
  vk::Buffer Handle() const {return 1;}
};
int main() {
  int instance=0, scheduler=0;
  bool fex_buffer_capture=false, fex_snapshot_boundary=false;
  const u64 upload_capacity=512;
  u8* upload_data=nullptr;
  u64 upload_base_offset=0, reserved_upload_capacity=0;
  vk::Buffer reserved_upload_buffer=VK_NULL_HANDLE;
  bool staging_reserved=false;
  std::unique_ptr<Buffer> transient_upload_buffer;
  Ring staging_buffer;
'''
        suffix = r'''
  assert(!reserve_upload_storage(0));
  assert(!reserve_upload_storage(513));
  assert(reserve_upload_storage(16));
  assert(upload_base_offset==99 && staging_reserved && reserved_upload_buffer==1);
  assert(reserve_upload_storage(32));
  assert(upload_base_offset==99 && staging_reserved && reserved_upload_capacity==32);
  assert(reserve_upload_storage(256));
  if(upload_base_offset!=0 || staging_reserved || reserved_upload_buffer!=2) return 3;
  assert(upload_data==transient_upload_buffer->mapped_data.data());
  assert(reserved_upload_capacity==256);
  assert(reserve_upload_storage(128));
  assert(upload_base_offset==0 && !staging_reserved);
  assert(!reserve_upload_storage(512)); // cannot replace a live dedicated reservation
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-upload-transition-') as directory:
            for label, body, expected_success in (
                ('fixed', function, True),
                ('old-witness', function.replace('upload_base_offset = 0;', '').replace('staging_reserved = false;', ''), False),
            ):
                cpp, exe = Path(directory)/(label+'.cpp'), Path(directory)/(label+'.exe')
                cpp.write_text(prefix+body+suffix)
                args = [str(cpp),f'/Fe:{exe}'] if msvc else [str(cpp),'-o',str(exe)]
                result = subprocess.run(compiler+args,cwd=directory,env=env,capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                result = subprocess.run([str(exe)],capture_output=True,text=True)
                self.assertEqual(result.returncode==0,expected_success,result.stdout+result.stderr)

if __name__ == '__main__':
    unittest.main()
