"""Host-only execution audit of production alias access accounting.

No Vulkan execution or device access. A modeled alias is not proof that the
same sequence occurs in The Order. Exit 1 intentionally denotes a counterexample.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests.test_gpu_idle_completion_publication_execution import body
from tests.test_pthread_cond_deadline_execution import compiler_command


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=False)
    core = ROOT/'funnel-arm/src/video_core'
    header = (core/'buffer_cache/buffer.h').read_text()
    raster = (core/'renderer_vulkan/vk_rasterizer.cpp').read_text()
    barrier = body(header, 'std::optional<vk::BufferMemoryBarrier2> GetBarrier(')
    finalize = body(raster, 'void Rasterizer::FinalizeCachedBufferBindings()')
    code = r'''
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
#include <optional>
#include <stdexcept>
#include <vector>
using u32=uint32_t;using u64=uint64_t;using VAddr=u64;
void check(bool x){if(!x)throw std::runtime_error("audit precondition");}
#define DEBUG_ASSERT(x) check(x)
namespace Common{template<class T>T AlignDown(T x,T a){return x/a*a;}}
namespace Shader{constexpr u32 NUM_BUFFERS=40;}
namespace vk{
using AccessFlags2=u64;using PipelineStageFlags2=u64;
struct AccessFlagBits2{
 static constexpr u64 eShaderRead=0x20,eShaderWrite=0x40;
 static constexpr u64 eTransferWrite=0x1000,eMemoryRead=0x8000,eMemoryWrite=0x10000;
};
struct PipelineStageFlagBits2{static constexpr u64 eAllCommands=0x10000;};
struct BufferMemoryBarrier2{
 u64 srcStageMask,srcAccessMask,dstStageMask,dstAccessMask,buffer,offset,size;
};
struct DescriptorBufferInfo{u64 buffer,offset,range;};
}
namespace VideoCore{
struct Buffer{
 u64 cpu_addr=0x10000,size_bytes=65536;
 struct {u64 buffer=123;}buffer;
 bool require_storage_buffer_read_write_barrier=false;
 u64 access_mask=0,stage=vk::PipelineStageFlagBits2::eAllCommands;
 u64 Offset(u64 a){return a-cpu_addr;}u64 Handle(){return buffer.buffer;}
''' + barrier + r'''
};
}
struct Cache{
 VideoCore::Buffer current;
 VideoCore::Buffer& GetRegisteredBufferForBinding(u64 a,u32 n){
  check(a>=current.cpu_addr && a+n<=current.cpu_addr+current.size_bytes);return current;
 }
};
struct Rasterizer{
 struct Pending{u64 address;u32 size,descriptor_index,push_binding,alignment;u64 access;};
 std::vector<Pending>cached_buffer_bindings;
 Cache buffer_cache;
 struct{void AddOffset(unsigned,unsigned){}}push_data;
 std::vector<vk::DescriptorBufferInfo>buffer_infos;
 std::vector<vk::BufferMemoryBarrier2>buffer_barriers;
 void FinalizeCachedBufferBindings();
};
''' + finalize + r'''
bool trial(const char* label,std::vector<u64> accesses,bool quirk){
 Rasterizer r;r.buffer_cache.current.require_storage_buffer_read_write_barrier=quirk;
 for(auto access:accesses){
  auto n=static_cast<u32>(r.buffer_infos.size());r.buffer_infos.push_back({0,0,0});
  r.cached_buffer_bindings.push_back({0x10000,4096,n,n,64,access});
 }
 r.FinalizeCachedBufferBindings();
 // The command consumes all aliases together AFTER this single preparation.
 // A writable alias executed even when the last descriptor was read-only.
 const auto tracked=r.buffer_cache.current.access_mask;
 auto repeated=r.buffer_cache.current;
 const auto next_rw=repeated.GetBarrier(0x60,0x10000);
 const bool repeated_safe=next_rw && (next_rw->srcAccessMask&0x40) &&
                          (next_rw->dstAccessMask&0x20);
 const auto next=r.buffer_cache.current.GetBarrier(0x20,0x10000);
 const bool safe=next && (next->srcAccessMask&0x40) && repeated_safe;
 std::printf("%s quirk=%d tracked=0x%llx nextReadBarrier=%d repeatedRW=%d safe=%d\n",
  label,quirk,static_cast<unsigned long long>(tracked),bool(next),repeated_safe,safe);
 return safe;
}
int main(){
 bool safe=true;
 for(bool quirk:{false,true}){
  safe &= trial("write_then_read_alias",{0x40,0x20},quirk);
  safe &= trial("read_then_write_control",{0x20,0x40},quirk);
  check(trial("single_write_control",{0x40},quirk));
  std::vector<u64> maximum(Shader::NUM_BUFFERS,0x20);maximum[0]=0x40;
  safe &= trial("forty_alias_capacity",maximum,quirk);
 }
 VideoCore::Buffer read_only;read_only.access_mask=0x20;
 check(!read_only.GetBarrier(0x20,0x10000));
 std::printf("alias_accounting=%s exactGameCause=0\n",safe?"SAFE":"UNSAFE");
 return safe?0:1;
}
'''
    source, binary = args.out/'audit.cpp', args.out/'audit.exe'
    source.write_text(code)
    command, env, msvc = compiler_command()
    command += ([str(source), '/Fe:'+str(binary), '/Fo:'+str(args.out/'audit.obj')]
                if msvc else [str(source), '-o', str(binary)])
    build = subprocess.run(command, cwd=args.out, env=env, capture_output=True, text=True)
    (args.out/'build.txt').write_text(build.stdout+build.stderr)
    assert build.returncode == 0, build.stdout+build.stderr
    run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=10)
    (args.out/'result.txt').write_text(run.stdout+run.stderr)
    (args.out/'record.json').write_text(json.dumps(dict(
        scope='host production-method counterexample; NOT exact game/GPU proof',
        source_sha256=hashlib.sha256((barrier+finalize).encode()).hexdigest(),
        compiler_exit=build.returncode, audit_exit=run.returncode), indent=2))
    print(run.stdout+run.stderr)
    return run.returncode


if __name__ == '__main__':
    raise SystemExit(main())
