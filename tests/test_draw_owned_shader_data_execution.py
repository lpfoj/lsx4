"""Execute production flat-data allocation and leases across preparation ticks."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.test_gpu_idle_completion_publication_execution import body
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / 'funnel-arm/src/video_core'


class DrawOwnedShaderData(unittest.TestCase):
    def test_consuming_tick_wrap_exhaustion_and_cancellation(self):
        cache = (CORE / 'buffer_cache/buffer_cache.cpp').read_text()
        stream = (CORE / 'buffer_cache/buffer.cpp').read_text()
        functions = '\n'.join(body(stream, signature) for signature in (
            'std::pair<u8*, u64> StreamBuffer::MapLeased(',
            'void StreamBuffer::CommitLeased(', 'void StreamBuffer::RetireLease(',
            'void StreamBuffer::CancelLease(', 'bool StreamBuffer::PreflightLeasedRange(',
            'bool StreamBuffer::LeaseOwnsBlock('))
        functions += '\n' + '\n'.join(body(cache, signature) for signature in (
            'void BufferCache::BeginReadOnlyDescriptorSnapshotBatch(',
            'std::pair<Buffer*, u64> BufferCache::CopyDrawOwnedShaderData(',
            'void BufferCache::RetireReadOnlyDescriptorSnapshotBatch(',
            'void BufferCache::CancelReadOnlyDescriptorSnapshotBatch('))
        source = r'''
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <functional>
#include <iostream>
#include <memory>
#include <optional>
#include <span>
#include <stdexcept>
#include <vector>
using u8=uint8_t; using u16=uint16_t; using u32=uint32_t; using u64=uint64_t;
void check(bool b) {if(!b) throw std::runtime_error("shader data lifetime");}
#define ASSERT(x) check(bool(x))
namespace Common {template<class T> T AlignUp(T x,T a){return (x+a-1)/a*a;}}
enum class MemoryUsage {Stream}; constexpr int AllFlags=0;
struct Instance {u64 NonCoherentAtomSize(){return 16;}int GetAllocator(){return 0;}};
int flushes=0;
template<class...T> void vmaFlushAllocation(T...){++flushes;}
struct Scheduler {
 u64 tick=1, completed=0; int waits=0;
 struct Pending {u64 tick; std::function<void()> fn;}; std::vector<Pending> pending;
 u64 CurrentTick(){return tick;} bool IsFree(u64 t){return t<=completed;}
 void Wait(u64 t){++waits; Finish(t);}
 void Finish(u64 t){completed=std::max(completed,t);tick=std::max(tick,t+1);
  for(auto& p:pending) if(p.fn && IsFree(p.tick)){p.fn();p.fn={};}}
 template<class F> void DeferOperation(F fn){
  auto owner=std::make_shared<F>(std::move(fn));
  pending.push_back({tick,[owner]{(*owner)();}});
 }
};
struct Buffer {
 static inline int live=0; static inline bool coherent=true;
 bool is_coherent; std::vector<u8> bytes; std::span<u8> mapped_data;
 struct {int allocation=0;} buffer;
 Buffer(Instance&,Scheduler&,MemoryUsage,int,int,u64 size):is_coherent(coherent),
  bytes(size),mapped_data(bytes){++live;}
 ~Buffer(){--live;}
};
struct StreamBuffer:Buffer {
 struct Lease {u64 id=0,generation=0,begin=0,end=0;
  explicit operator bool()const{return id!=0;}};
 struct ActiveLease {Lease range;};
 struct LeaseBlock {u64 generation=0,retire_tick=0;u32 provisional_refs=0;};
 // Reduced block/ring sizes force the exact production wrap branch quickly.
 static constexpr u64 LeaseBlockSize=16;
 Instance* instance; Scheduler* scheduler; MemoryUsage usage=MemoryUsage::Stream;
 u64 size_bytes=64,offset=0,mapped_size=0,request_count=0,requested_bytes=0;
 u64 max_request_bytes=0,failed_request_count=0,wrap_count=0,max_mapped_end=0;
 u64 forced_wait_count=0,ring_generation=0,next_lease_id=1;
 std::vector<LeaseBlock> lease_blocks=std::vector<LeaseBlock>(4);
 std::optional<ActiveLease> active_lease;
 StreamBuffer(Instance&i,Scheduler&s):Buffer(i,s,MemoryUsage::Stream,0,0,64),instance(&i),scheduler(&s){}
 std::pair<u8*,u64> MapLeased(u64,u64,bool,Lease&);
 void CommitLeased(const Lease&);void RetireLease(const Lease&,u64);
 void CancelLease(const Lease&);bool PreflightLeasedRange(u64,u64,bool,const ActiveLease*);
 bool LeaseOwnsBlock(const ActiveLease&,u16)const;
};
struct BufferCache {
 Instance instance; Scheduler scheduler;
 std::unique_ptr<StreamBuffer> descriptor_snapshot_buffer;
 bool arena_available=true,descriptor_snapshot_batch_active=false;
 StreamBuffer::Lease descriptor_snapshot_batch_lease;
 u64 descriptor_snapshot_batches_started=0,descriptor_snapshot_batches_retired=0;
 u64 descriptor_snapshot_batches_canceled=0,descriptor_snapshot_max_tick_lag=0;
 u64 descriptor_snapshot_batch_initial_tick=0;
 std::vector<std::unique_ptr<Buffer>> draw_owned_shader_fallbacks;
 StreamBuffer* EnsureDescriptorSnapshotBuffer(){
  if(!arena_available)return nullptr;
  if(!descriptor_snapshot_buffer)
   descriptor_snapshot_buffer=std::make_unique<StreamBuffer>(instance,scheduler);
  return descriptor_snapshot_buffer.get();
 }
 void BeginDescriptorProtectionCohortDiagnosticBatch(){}
 void EndDescriptorProtectionCohortDiagnosticBatch(){}
 void BeginReadOnlyDescriptorSnapshotBatch()noexcept;
 std::pair<Buffer*,u64> CopyDrawOwnedShaderData(std::span<const u32>,u64);
 void RetireReadOnlyDescriptorSnapshotBatch(u64)noexcept;
 void CancelReadOnlyDescriptorSnapshotBatch()noexcept;
};
''' + functions + r'''
bool equal(Buffer* b,u64 at,std::span<const u32> data){
 return std::memcmp(b->mapped_data.data()+at,data.data(),data.size_bytes())==0;
}
void across_wrap(bool negative) {
 BufferCache c; std::vector<u32> seed(12,0x11111111),a(4,0xaaaaaaaa);
 std::vector<u32> b(2,0xbbbbbbbb),large(14,0xcccccccc);
 c.BeginReadOnlyDescriptorSnapshotBatch();c.CopyDrawOwnedShaderData(seed,4);
 c.RetireReadOnlyDescriptorSnapshotBatch(1);c.scheduler.Finish(1);
 c.BeginReadOnlyDescriptorSnapshotBatch();
 const auto [ab,ao]=c.CopyDrawOwnedShaderData(a,4);check(ao==48);
 c.scheduler.Finish(2); // Resource preparation advanced; consumer is tick3.
 const auto [bb,bo]=c.CopyDrawOwnedShaderData(b,4);
 check(bb!=ab && equal(ab,ao,a) && equal(bb,bo,b)); // No mid-batch wrap.
 check(c.draw_owned_shader_fallbacks.size()==1);
 c.RetireReadOnlyDescriptorSnapshotBatch(negative?2:3);
 check(c.scheduler.pending.size()==1 && c.scheduler.pending[0].tick==3);
 c.BeginReadOnlyDescriptorSnapshotBatch();
 const auto [lb,lo]=c.CopyDrawOwnedShaderData(large,4);
 if(negative){check(lb==ab && !equal(ab,ao,a));return;}
 check(lb!=ab && equal(ab,ao,a)); // Old bytes survive next request.
 c.CancelReadOnlyDescriptorSnapshotBatch();
 check(equal(bb,bo,b)); // Still owned by already recorded tick3, not canceled.
 c.scheduler.Finish(3);
 c.BeginReadOnlyDescriptorSnapshotBatch();
 const auto [rb,ro]=c.CopyDrawOwnedShaderData(large,4);
 check(rb==ab && ro==0 && equal(rb,ro,large));
 c.CancelReadOnlyDescriptorSnapshotBatch();
 check(!c.descriptor_snapshot_buffer->active_lease);
 check(c.scheduler.waits==0); // No global drain was introduced.
}
void unavailable_and_cancel(){
 BufferCache c;c.arena_available=false; Buffer::coherent=false;
 const int prior=Buffer::live;std::vector<u32> data(3,0xdeadbeef);
 c.BeginReadOnlyDescriptorSnapshotBatch();
 const auto [b,at]=c.CopyDrawOwnedShaderData(data,256);
 check(at==0 && b->bytes.size()==16 && equal(b,at,data) && flushes>0);
 c.scheduler.Finish(1);check(Buffer::live==prior+1);
 c.RetireReadOnlyDescriptorSnapshotBatch(2);c.scheduler.Finish(2);
 check(Buffer::live==prior);
 c.BeginReadOnlyDescriptorSnapshotBatch();c.CopyDrawOwnedShaderData(data,4);
 c.CancelReadOnlyDescriptorSnapshotBatch();check(Buffer::live==prior);
 Buffer::coherent=true;
}
int main(){
 across_wrap(false);across_wrap(true);unavailable_and_cancel();
 check(Buffer::live==0);
 std::cout<<"production flat-data lease/retire/wrap/fallback/cancel PASS; "
             "negative copy-time retirement DETECTED; exactGameCause=0\n";
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-flat-lease-') as temp:
            cpp = Path(temp) / 'test.cpp'
            exe = Path(temp) / ('test.exe' if os.name == 'nt' else 'test')
            cpp.write_text(source)
            command = compiler + ([str(cpp), '/Fe:' + str(exe)] if msvc
                                  else [str(cpp), '-o', str(exe)])
            built = subprocess.run(command, cwd=temp, env=env, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            ran = subprocess.run([str(exe)], capture_output=True, text=True)
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
            print(ran.stdout.strip())

    def test_android_flatbuf_route_uses_owned_copy(self):
        source = (CORE / 'renderer_vulkan/vk_rasterizer.cpp').read_text()
        branch = source.split('} else if (desc.buffer_type == Shader::BufferType::Flatbuf)', 1)[1]
        android = branch.split('#ifdef __ANDROID__', 1)[1].split('#else', 1)[0]
        self.assertIn('CopyDrawOwnedShaderData(flattened_user_data, alignment)', android)
        self.assertNotIn('GetUtilityBuffer', android)


if __name__ == '__main__':
    unittest.main()
