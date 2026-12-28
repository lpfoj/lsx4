"""Reproduce cross-wrap draw retirement with unmodified production ring methods.

Host-only scheduling model; no device, game state or renderer modifications.
An unsafe outcome is a source contract finding, NOT proof of The Order's cause.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests.test_gpu_idle_completion_publication_execution import body
from tests.test_pthread_cond_deadline_execution import compiler_command


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    args.output.mkdir(exist_ok=False)
    original = (ROOT / 'funnel-arm/src/video_core/buffer_cache/buffer.cpp').read_text()
    signatures = (
        'std::pair<u8*, u64> StreamBuffer::Map(',
        'void StreamBuffer::Commit()',
        'void StreamBuffer::RetainCurrentAllocation()',
        'void StreamBuffer::ReserveWatches(',
        'bool StreamBuffer::WaitPendingOperations(',
        'bool StreamBuffer::PreflightWrap(',
    )
    functions = '\n'.join(body(original, signature) for signature in signatures)
    code = r'''
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <iostream>
#include <optional>
#include <stdexcept>
#include <utility>
#include <vector>
using u64=std::uint64_t; using u8=std::uint8_t;
namespace Common { template<class T> T AlignUp(T x,T a){return (x+a-1)/a*a;} }
enum class MemoryUsage {Stream,Download};
struct Instance {u64 NonCoherentAtomSize(){return 1;}int GetAllocator(){return 0;}};
template<class... T> void vmaInvalidateAllocation(T...){}
template<class... T> void vmaFlushAllocation(T...){}
struct Scheduler {
 u64 tick=1, completed=0;
 u64 CurrentTick(){return tick;}
 bool IsFree(u64 t){return t<=completed;}
 void Wait(u64 t){completed=std::max(completed,t);if(t>=tick)tick=t+1;}
};
struct StreamBuffer {
 struct Watch {u64 tick=0,upper_bound=0;};
 Scheduler state; Scheduler* scheduler=&state;
 Instance physical; Instance* instance=&physical;
 struct {int allocation=0;} buffer;
 bool is_coherent=true; MemoryUsage usage=MemoryUsage::Stream;
 u64 size_bytes=64,offset=0,mapped_size=0;
 std::vector<u8> mapped_data=std::vector<u8>(64);
 std::vector<Watch> current_watches,previous_watches;
 std::size_t current_watch_cursor=0,wait_cursor=0;
 std::optional<std::size_t> invalidation_mark;
 u64 wait_bound=0,request_count=0,requested_bytes=0,max_request_bytes=0;
 u64 failed_request_count=0,wrap_count=0,max_mapped_end=0,forced_wait_count=0;
 static constexpr std::size_t WATCHES_RESERVE_CHUNK=16;
 std::pair<u8*,u64> Map(u64,u64=1,bool=true);
 void Commit(); void RetainCurrentAllocation();
 void ReserveWatches(std::vector<Watch>&,std::size_t);
 bool WaitPendingOperations(u64,bool);bool PreflightWrap(u64,bool);
 u64 Copy(u64 count,u8 value){auto [p,at]=Map(count);if(!p)throw std::runtime_error("map");
  std::memset(p,value,count);Commit();return at;}
};
''' + functions + r'''
// Advance a scheduler tick during draw preparation, after one flat-buffer
// allocation and before the final RetainCurrentAllocation call. The optional
// wrap models further utility allocations by subsequent resource preparation.
bool scenario(bool tick_change,bool wrap){
 StreamBuffer ring;
 ring.Copy(48,0x11);ring.scheduler->Wait(1); // Retired older draw, tick2.
 const u64 first=ring.Copy(wrap?16:8,0xa1);
 if(tick_change)ring.scheduler->Wait(2); // Preparation can submit/wait.
 ring.Copy(8,0xb2); // Wrap if first allocation ended at the ring boundary.
 ring.RetainCurrentAllocation();
 const u64 consuming_tick=ring.scheduler->CurrentTick(); // Draw is recorded here.
 // Next draw requests space intersecting first, before consuming_tick retires.
 const auto [pointer,at]=ring.Map(wrap?56:16,1,false);
 const bool overlaps=pointer && at<first+8 && at+(wrap?56:16)>first;
 const bool unsafe=overlaps && !ring.scheduler->IsFree(consuming_tick);
 if(pointer)std::memset(pointer,0xc3,wrap?56:16);
 std::cout<<"tickChange="<<tick_change<<" wrap="<<wrap<<" consume="<<consuming_tick
          <<" complete="<<ring.scheduler->completed<<" old="<<first
          <<" next="<<at<<" admitted="<<(pointer!=nullptr)<<" unsafe="<<unsafe<<'\n';
 return unsafe;
}
int main(){
 const bool no_change=scenario(false,true);
 const bool no_wrap=scenario(true,false);
 const bool cross_wrap=scenario(true,true);
 if(no_change||no_wrap){std::cerr<<"Control failed\n";return 2;}
 std::cout<<"control_no_tick_change=PASS control_no_wrap=PASS cross_wrap_retirement="
          <<(cross_wrap?"UNSAFE":"SAFE")<<" exactGameCause=0\n";
 return cross_wrap?1:0;
}
'''
    source = args.output / 'audit.cpp'
    binary = args.output / ('audit.exe' if os.name == 'nt' else 'audit')
    source.write_text(code)
    command, env, msvc = compiler_command()
    command += ([str(source), '/Fe:' + str(binary), '/Fo:' + str(args.output / 'audit.obj')]
                if msvc else [str(source), '-o', str(binary)])
    build = subprocess.run(command, cwd=args.output, env=env, capture_output=True, timeout=60)
    (args.output / 'build.txt').write_bytes(build.stdout + build.stderr)
    assert build.returncode == 0, (build.stdout + build.stderr).decode(errors='replace')
    result = subprocess.run([str(binary)], capture_output=True, timeout=10)
    (args.output / 'result.txt').write_bytes(result.stdout + result.stderr)
    (args.output / 'record.json').write_text(json.dumps(dict(
        source_sha256=hashlib.sha256(original.encode()).hexdigest(),
        extracted_sha256=hashlib.sha256(functions.encode()).hexdigest(),
        returncode=result.returncode, scope='host scheduling model, NOT game cause'), indent=2))
    print(result.stdout.decode(), end='')
    print(result.stderr.decode(), end='')
    return result.returncode


if __name__ == '__main__':
    sys.exit(main())
