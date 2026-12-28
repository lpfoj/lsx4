"""Execute PS5 AMPR ordering, counter widths, cancellation and memory faults."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5AmprEngine(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_counter_wait_does_not_starve_producer_and_completion_is_last(self):
        header = (ROOT / 'src/executor/ps5_desktop/ampr_command_engine.h').as_posix()
        compact_header = (ROOT / 'src/executor/ps5_desktop/apr_compact_records.h').as_posix()
        self.execute('#include "' + header + '"\n#include "' + compact_header + '"\n' + r'''
#include <cassert>
#include <cstdlib>
using namespace Lsx4::Ps5Desktop;
using E=AmprCommandEngine;using C=E::Command;
int main(){
 std::atomic<bool> cancel=false,finished=false;
 std::thread watchdog([&]{for(int n=0;n<3000&&!finished;++n)
  std::this_thread::sleep_for(std::chrono::milliseconds(1));if(!finished)std::abort();});
 std::atomic<uint64_t> address{0};std::atomic<unsigned> effects{0},published{0};
 E engine([&](uint64_t a,uint64_t& v){if(a!=0x1000)return false;v=address.load(std::memory_order_acquire);return true;});
 C wait;wait.kind=C::Kind::WaitCounter;wait.source=17;wait.value=7;wait.compare=0;
 C action;action.action=[&]{effects.fetch_add(1);return 0u;};
 auto waiting=engine.Submit(0,{wait,action},[&](uint32_t error,uint32_t offset){
  assert(error==0&&offset==0&&effects==1);published.fetch_add(1);return true;});
 C write;write.kind=C::Kind::WriteCounter;write.source=17;write.value=7;
 auto producer=engine.Submit(1,{write},{});
 assert(E::Wait(waiting,cancel)==0&&E::Wait(producer,cancel)==0&&published==1);
 C address_wait;address_wait.kind=C::Kind::WaitAddress;address_wait.source=0x1000;address_wait.value=99;
 auto blocked=engine.Submit(0,{address_wait,action},{});
 C set;set.action=[&]{address.store(99,std::memory_order_release);return 0u;};
 auto other=engine.Submit(6,{set},{});
 assert(E::Wait(other,cancel)==0&&E::Wait(blocked,cancel)==0&&effects==2);
 // Invalid memory reports failure, not an unsatisfied wait forever.
 address_wait.source=0xdead;address_wait.offset=64;
 auto fault=engine.Submit(0,{address_wait,action},[&](uint32_t error,uint32_t offset){
  assert(error==E::MemoryFault&&offset==64);return true;});
 assert(E::Wait(fault,cancel)==E::MemoryFault&&effects==2);
 // Writes are application-only; 128..255 remain read-only shared counters.
 write.source=128;auto bad=engine.Submit(0,{write,action},{});
 assert(E::Wait(bad,cancel)==E::InvalidArgument&&effects==2);
 assert(!engine.Submit(7,{},{}));
 // Admission publishes the waitable ID before any side effect; failure queues nothing.
 bool admitted=false;
 auto accepted=engine.Submit(0,{action},[&](uint32_t,uint32_t){assert(admitted);return true;},
  [&](const std::shared_ptr<E::Completion>& c){assert(c&&!c->done);admitted=true;return true;});
 assert(E::Wait(accepted,cancel)==0&&effects==3);
 assert(!engine.Submit(0,{action},{},[](const auto&){return false;})&&effects==3);
 auto publication_fault=engine.Submit(0,{action},[](uint32_t,uint32_t){return false;});
 assert(E::Wait(publication_fault,cancel)==E::MemoryFault);
 wait.source=255;wait.value=1;
 auto cancelled=engine.Submit(0,{wait,action},{});engine.Stop();
 assert(E::Wait(cancelled,cancel)==E::Cancelled&&effects==4);
 assert(!engine.Submit(0,{},{}));
 finished=true;watchdog.join();
}
''')

    def test_compare_widths_and_typed_stack_arguments(self):
        header = (ROOT / 'src/executor/ps5_desktop/ampr_command_engine.h').as_posix()
        runtime = (ROOT / 'src/executor/ps5_desktop/ampr_runtime_commands.inl').read_text(encoding='utf-8')
        branch = execution.block(runtime, 'bool TryAppendAprSynchronization(')
        self.execute('#include "' + header + '"\n' + r'''
#include <cassert>
#include <cstring>
using namespace Lsx4::Ps5Desktop;
namespace Lsx4::Translation {struct HleBridgeRequest{std::array<uint64_t,6> integer_arguments{};uint64_t guest_stack{};};}
struct {std::atomic<bool> scoped_imports=true;}g_runtime;
uint64_t OrbisError(uint32_t e){return uint64_t(int64_t(int32_t(e)));}
unsigned appended=0;uint64_t flush=0;bool readable=true;
std::array<uint8_t,32> record;
bool TryReadGuestBytes(uint64_t a,void* out,size_t n){
 if(!readable||a!=0x2010||n!=8)return false;std::memcpy(out,&flush,8);return true;}
bool TryAppendAprRecord(uint64_t a,const void* data,size_t n){
 if(a!=0x1000||n!=32)return false;++appended;std::memcpy(record.data(),data,n);return true;}
''' + branch + r'''
int main(){
 for(bool counter:{false,true})for(uint8_t compare=0;compare<7;++compare){
  assert(AmprCompare(1,1,compare,counter)==(compare==0||compare==4));
 }
 assert(AmprCompare(0x80000000,0,6,true));
 assert(!AmprCompare(0x80000000,0,6,false));
 assert(AmprCompare(0x8000000000000000ULL,0,6,false));
 assert(AmprCompare(0,0xffffffff,4,true)); // wrapping 32-bit counter distance
 assert(!AmprCompare(0xffffffff,0,4,true));
 Lsx4::Translation::HleBridgeRequest r;r.integer_arguments={0x1000,255,1,7,0,0};r.guest_stack=0x2000;uint64_t result;
 assert(TryAppendAprSynchronization(r,5,result)&&result==0&&appended==1);
 uint64_t index;std::memcpy(&index,record.data()+8,8);assert(index==255);
 flush=1;assert(TryAppendAprSynchronization(r,5,result)&&result==OrbisError(0x8002004e)&&appended==1);flush=0;
 readable=false;assert(TryAppendAprSynchronization(r,5,result)&&result==OrbisError(0x80020101)&&appended==1);readable=true;
 r.guest_stack=UINT64_MAX-8;assert(TryAppendAprSynchronization(r,5,result)&&result==OrbisError(0x80020101));
 r.guest_stack=0x2000;r.integer_arguments[1]=128;
 assert(TryAppendAprSynchronization(r,6,result)&&result==OrbisError(0x80020003));
 r.integer_arguments[1]=127;assert(TryAppendAprSynchronization(r,6,result)&&result==0);
 auto before=appended;r.integer_arguments[2]=0;
 assert(TryAppendAprSynchronization(r,6,result)&&result==OrbisError(0x8002004e)&&appended==before);
 g_runtime.scoped_imports=false;assert(TryAppendAprSynchronization(r,4,result)&&result==OrbisError(0x8002004e));
}
''')

    def test_legacy_routes_remain_and_shutdown_precedes_unmap(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        for function in ['bool TryReadAprFile(', 'bool TrySubmitAprCommandBuffer(', 'bool TryWaitAprCommandBuffer(']:
            if function == 'bool TryReadAprFile(':

                start = source.index(function)
                body = source[start:source.index('bool TryConstructAprCommandBuffer(', start)]
            else:
                body = execution.block(source, function)
            self.assertIn('scoped_imports.load(', body)
        reset = execution.block(source, 'extern "C" void executor_lsx4_ps5_runtime_reset()')
        self.assertLess(reset.index('ShutdownAprEngine();'), reset.index('g_runtime.mappings.Clear'))
        self.assertLess(reset.index('ShutdownAprEngine();'), reset.index('thread.join()'))
        self.assertIn('apr_async_submissions.clear()', reset)

    def test_current_submission_snapshots_commands_leases_file_and_waits_before_io(self):
        source = (ROOT / 'src/executor/ps5_desktop/ampr_runtime_commands.inl').read_text(encoding='utf-8')
        functions = '\n'.join(execution.block(source, name) for name in [
            'std::shared_ptr<Lsx4::Ps5Desktop::AmprCommandEngine> GetAprEngine()',
            'void ShutdownAprEngine()', 'bool TrySubmitAprCurrent(', 'bool TryWaitAprCurrent('])
        header = (ROOT / 'src/executor/ps5_desktop/ampr_command_engine.h').as_posix()
        compact_header = (ROOT / 'src/executor/ps5_desktop/apr_compact_records.h').as_posix()
        self.execute('#include "' + header + '"\n#include "' + compact_header + '"\n' + r'''
#include <algorithm>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <limits>
#include <map>
#include <sys/types.h>
#define fseeko _fseeki64
using namespace Lsx4::Ps5Desktop;
namespace Lsx4::Translation {struct HleBridgeRequest{std::array<uint64_t,6> integer_arguments{};};}
struct Buffer {uint64_t buffer,size,write_offset;AprCompactState compact;};
struct AprCompletionEvent {uint64_t event_queue,ident,user_data,completion_token;};
struct Runtime {
 std::mutex mutex;std::atomic<bool> shutdown_requested=false;
 std::shared_ptr<AmprCommandEngine> apr_engine;
 std::unordered_map<uint64_t,Buffer> apr_command_buffers;
 std::unordered_map<uint32_t,std::filesystem::path> apr_files;
 std::unordered_map<uint64_t,std::vector<std::array<uint8_t,32>>> guest_event_queues;
 std::condition_variable guest_event_queue_condition;
 uint32_t next_apr_submission_id=1;
 std::unordered_map<uint32_t,std::shared_ptr<AmprCommandEngine::Completion>> apr_async_submissions;
 std::unordered_map<uint32_t,int> apr_submissions;
} g_runtime;
alignas(16) std::array<uint8_t,512> memory{};
constexpr unsigned LSX4_PS5_GUEST_READ=1,LSX4_PS5_GUEST_WRITE=2;
uint64_t addr(unsigned n){return reinterpret_cast<uint64_t>(memory.data()+n);}
bool HasAccessLocked(uint64_t a,uint64_t n,unsigned){return a>=addr(0)&&a<=addr(512)&&n<=addr(512)-a;}
bool TryReadGuestBytes(uint64_t a,void* p,size_t n){std::lock_guard lock(g_runtime.mutex);
 if(!HasAccessLocked(a,n,1))return false;std::memcpy(p,reinterpret_cast<void*>(a),n);return true;}
bool TryWriteGuestBytes(uint64_t a,const void* p,size_t n){std::lock_guard lock(g_runtime.mutex);
 if(!HasAccessLocked(a,n,2))return false;std::memcpy(reinterpret_cast<void*>(a),p,n);return true;}
uint64_t OrbisError(uint32_t e){return uint64_t(int64_t(int32_t(e)));}
uint32_t ExecuteAmmCurrent(uint32_t,uint64_t,uint64_t,uint64_t,uint32_t,int32_t){return 0x8002004e;}
void put(unsigned at,uint64_t v,unsigned size=8){std::memcpy(memory.data()+at,&v,size);}
uint32_t u32(unsigned at){uint32_t v;TryReadGuestBytes(addr(at),&v,4);return v;}
''' + functions + r'''
int main(){
 std::ofstream("ampr-input.bin",std::ios::binary).write("DATA",4);
 g_runtime.apr_files[7]="ampr-input.bin";
 // wait counter 17 == 9, then read four bytes. Read must not execute at append/submit.
 put(0,5,4);put(8,17);put(16,9);put(32,1,4);put(36,7,4);put(40,addr(300));put(48,4);put(56,0);
 g_runtime.apr_command_buffers[addr(0)]={addr(0),128,80};
 Lsx4::Translation::HleBridgeRequest request;request.integer_arguments={addr(0),0,addr(400),addr(416),0,0};
 uint64_t result;
 assert(TrySubmitAprCurrent(request,result)&&result==0);const auto waiting=u32(416);assert(waiting!=0);
 assert(u32(0)==5);
 // Mutate original record and retire its file ID after acceptance. The submission
 // retains its private command snapshot and opened file lease.
 put(48,0);g_runtime.apr_files.erase(7);
 assert(u32(300)==0);
 put(128,6,4);put(136,17);put(144,9);
 g_runtime.apr_command_buffers[addr(128)]={addr(128),32,32};
 request.integer_arguments={addr(128),1,addr(424),addr(440),0,0};
 assert(TrySubmitAprCurrent(request,result)&&result==0);const auto producer=u32(440);
 assert(TryWaitAprCurrent(waiting,result)&&result==0);
 assert(TryWaitAprCurrent(producer,result)&&result==0);
 assert(std::memcmp(memory.data()+300,"DATA",4)==0&&u32(400)==0&&u32(404)==0);
 assert(TryWaitAprCurrent(waiting,result)&&result==OrbisError(0x80020002));
 assert(g_runtime.apr_async_submissions.empty());
 // A compact read uses the full immutable host payload but consumes only 20
 // guest bytes. It still waits behind the preceding counter operation.
 g_runtime.apr_files[7]="ampr-input.bin";
 put(0,5,4);put(8,17);put(16,10);put(32,0x17,4);
 AprCompactRecord compact;compact.guest_size=20;compact.guest_opcode=0x17;
 const uint32_t type=1,file=7;const uint64_t destination=addr(340),size=4,file_offset=0;
 std::memcpy(compact.payload.data(),&type,4);std::memcpy(compact.payload.data()+4,&file,4);
 std::memcpy(compact.payload.data()+8,&destination,8);std::memcpy(compact.payload.data()+16,&size,8);
 std::memcpy(compact.payload.data()+24,&file_offset,8);
 g_runtime.apr_command_buffers[addr(0)]={addr(0),128,52};
 g_runtime.apr_command_buffers[addr(0)].compact.records.emplace(32,compact);
 request.integer_arguments={addr(0),0,addr(400),addr(416),0,0};
 assert(TrySubmitAprCurrent(request,result)&&result==0);const auto compact_waiting=u32(416);
 g_runtime.apr_command_buffers[addr(0)].compact.records.clear();put(32,99,4);g_runtime.apr_files.erase(7);
 assert(u32(340)==0);
 put(128,6,4);put(136,17);put(144,10);
 request.integer_arguments={addr(128),0,addr(424),addr(440),0,0};
 assert(TrySubmitAprCurrent(request,result,1,32)&&result==0);
 const auto compact_producer=u32(440);
 assert(TryWaitAprCurrent(compact_waiting,result)&&result==0);
 assert(TryWaitAprCurrent(compact_producer,result)&&result==0);
 assert(std::memcmp(memory.data()+340,"DATA",4)==0);
 // Unknown tail rejected before preceding write action can execute.
 put(192,3,4);put(200,addr(320));put(208,123);put(224,99,4);
 g_runtime.apr_command_buffers[addr(192)]={addr(192),64,64};
 request.integer_arguments={addr(192),0,addr(400),addr(416),0,0};
 assert(TrySubmitAprCurrent(request,result)&&result==OrbisError(AmprCommandEngine::InvalidArgument));
 assert(u32(320)==0);
 // Inaccessible completion output prevents any queued side effect.
 g_runtime.apr_command_buffers[addr(192)].write_offset=32;request.integer_arguments[2]=addr(509);
 assert(TrySubmitAprCurrent(request,result)&&result==OrbisError(AmprCommandEngine::MemoryFault));
 assert(u32(320)==0);
 ShutdownAprEngine();
}
''')


if __name__ == '__main__':
    unittest.main()
