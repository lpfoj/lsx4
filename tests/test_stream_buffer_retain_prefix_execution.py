"""Execute stream retirement with old packets completed and a new reader pending."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from tests.test_android_ps5_terminal_exit_execution import method
from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]


class RetainedPrefix(unittest.TestCase):
    def test_actual_retain_protects_every_retained_byte_until_latest_reader(self):
        source = (ROOT / 'funnel-arm/src/video_core/buffer_cache/buffer.cpp').read_text(encoding='utf-8')
        bodies = '\n'.join(method(source, sig) for sig in (
            'std::pair<u8*, u64> StreamBuffer::Map(', 'void StreamBuffer::Commit()',
            'void StreamBuffer::RetainCurrentAllocation()',
            'bool StreamBuffer::WaitPendingOperations(', 'bool StreamBuffer::PreflightWrap('))
        code = r'''
#include <algorithm>
#include <cstdint>
#include <iostream>
#include <optional>
#include <stdexcept>
#include <utility>
#include <vector>
using u8=std::uint8_t;using u64=std::uint64_t;
namespace Common{u64 AlignUp(u64 n,u64 a){return ((n+a-1)/a)*a;}}
enum class MemoryUsage{Stream,Download};
void vmaInvalidateAllocation(int,int,u64,u64){}void vmaFlushAllocation(int,int,u64,u64){}
struct Instance{int GetAllocator(){return 0;}u64 NonCoherentAtomSize(){return 4;}};
struct Timeline{u64 tick=1,done=0;unsigned waits=0;
 u64 CurrentTick(){return tick;}bool IsFree(u64 n){return n<=done;}void Wait(u64 n){++waits;done=std::max(done,n);}};
struct StreamBuffer{
 struct Watch{u64 tick=0,upper_bound=0;};
 Instance device;Instance*instance=&device;Timeline time;Timeline*scheduler=&time;
 struct{int allocation=0;}buffer;
 bool is_coherent=true;MemoryUsage usage=MemoryUsage::Stream;
 u64 offset=0,mapped_size=4,current_watch_cursor=0,forced_wait_count=0;
 u64 size_bytes=16,request_count=0,requested_bytes=0,max_request_bytes=0,failed_request_count=0;
 u64 wrap_count=0,wait_cursor=0,wait_bound=0,max_mapped_end=0;
 std::optional<size_t>invalidation_mark;std::vector<u8>mapped_data=std::vector<u8>(16);
 std::vector<Watch>current_watches=std::vector<Watch>(8);static constexpr unsigned WATCHES_RESERVE_CHUNK=8;
 std::vector<Watch>previous_watches=std::vector<Watch>(8);
 void ReserveWatches(std::vector<Watch>&w,size_t n){w.resize(w.size()+n);}
 std::pair<u8*,u64>Map(u64,u64,bool);
 void Commit();void RetainCurrentAllocation();bool PreflightWrap(u64,bool);bool WaitPendingOperations(u64,bool);
};
BODIES
void require(bool b,const char*m){if(!b)throw std::runtime_error(m);}
int main(){try{
 {StreamBuffer b;b.Commit();b.time.tick=2;b.time.done=1;b.RetainCurrentAllocation();
  require(!b.PreflightWrap(4,false),"retained bytes became reusable after only the OLD packet completed");
  require(b.time.waits==0,"nonblocking probe waited");b.time.done=2;require(b.PreflightWrap(4,false),"completed reader did not release bytes");}
 {StreamBuffer b;b.Commit();b.time.tick=2;b.Commit();b.time.tick=3;b.time.done=2;b.RetainCurrentAllocation();
  require(!b.PreflightWrap(1,false)&&!b.PreflightWrap(4,false)&&!b.PreflightWrap(8,false),"only the last watch was protected");
  require(b.PreflightWrap(8,true)&&b.time.waits==1&&b.forced_wait_count==1,"wait did not use the real consuming packet");}
 {StreamBuffer b;b.Commit();b.time.tick=2;b.Commit();b.time.done=1;
  require(b.PreflightWrap(4,false)&&!b.PreflightWrap(8,false),"ordinary non-retained ring lost granular retirement");}
 {StreamBuffer b;b.RetainCurrentAllocation();require(b.current_watch_cursor==0,"empty allocation acquired a fence");
  b.Commit();for(unsigned n=2;n<10002;++n){b.time.tick=n;b.RetainCurrentAllocation();}
  require(b.current_watch_cursor==1&&b.current_watches.size()==8,"retains grew an unbounded duplicate watch list");
  b.time.done=10000;require(!b.PreflightWrap(4,false),"latest reader lost");b.time.done=10001;require(b.PreflightWrap(4,false),"retained range leaked");}
 {StreamBuffer b;auto first=b.Map(12,4,false);require(first.first&&first.second==0,"first mapping failed");b.Commit();
  b.time.tick=2;b.RetainCurrentAllocation();b.time.done=1;
  require(!b.Map(8,4,false).first,"real Map wrapped across pending retained bytes");
  require(b.offset==12&&b.current_watch_cursor==1&&!b.invalidation_mark&&b.wrap_count==0,
          "failed nonblocking Map mutated ring generation");
  b.time.done=2;auto next=b.Map(8,4,false);require(next.first&&next.second==0,"completed wrap failed");b.Commit();
  b.time.tick=3;b.RetainCurrentAllocation();
  auto tail=b.Map(8,4,false);require(tail.first&&tail.second==8,"unused tail was unnecessarily stalled");b.Commit();
  require(!b.Map(4,4,false).first,"second wrap lost the actual consumer fence");
  require(b.Map(4,4,true).first&&b.time.done==3&&b.forced_wait_count==1,
          "blocking Map did not retire exactly the pending consumer");b.Commit();
  require(b.offset==4&&b.wrap_count==2,"two-generation ring did not remain usable");}
 std::cout<<"PASS real retirement: old/new packet race, full prefix, ordinary ring,10000 retains, two actual Map/Wait wrap generations\n";return 0;
}catch(const std::exception&e){std::cerr<<e.what();return 1;}}
'''.replace('BODIES', bodies)
        with tempfile.TemporaryDirectory(prefix='lsx4-retain-prefix-') as raw:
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


if __name__ == '__main__':
    unittest.main()
