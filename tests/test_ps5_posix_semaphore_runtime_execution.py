"""Production PS5 POSIX semaphore ABI, blocking, errno and busy retirement."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]


class Ps5PosixSemaphore(unittest.TestCase):
    def test_production_dispatch(self):
        source = r'''
#include <algorithm>
#include <array>
#include <atomic>
#include <cassert>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstring>
#include <future>
#include <memory>
#include <mutex>
#include <optional>
#include <string_view>
#include <thread>
#include <unordered_map>
#include <vector>
struct {std::atomic<bool> shutdown_requested{};} g_runtime;
struct Range{uint64_t address;size_t size;bool write;};std::vector<Range> ranges;std::mutex memory_mutex;
template<class T>uint64_t mapped(T&v,bool write=true){auto p=reinterpret_cast<uint64_t>(&v);ranges.push_back({p,sizeof(v),write});return p;}
bool access(uint64_t p,size_t n,bool write){for(auto r:ranges)if((!write||r.write)&&p>=r.address&&p-r.address<=r.size&&n<=r.size-(p-r.address))return true;return false;}
bool TryWriteGuestBytes(uint64_t p,const void*v,size_t n){std::lock_guard l(memory_mutex);if(!access(p,n,true))return false;std::memcpy(reinterpret_cast<void*>(p),v,n);return true;}
bool TryReadGuestBytes(uint64_t p,void*v,size_t n){std::lock_guard l(memory_mutex);if(!access(p,n,false))return false;std::memcpy(v,reinterpret_cast<void*>(p),n);return true;}
int errno_slot=0;uint64_t errno_address;uint64_t CurrentThreadTlsScratch(uint64_t offset){assert(offset==0x40);return errno_address;}
std::atomic<int> canceled{};bool CompletePs5GuestExecution(int){++canceled;return true;}
namespace Lsx4::Translation {struct HleBridgeRequest {std::array<uint64_t,6> integer_arguments{};};}
''' + '#include "' + (ROOT / 'src/executor/ps5_desktop/posix_semaphore_runtime.inl').as_posix() + '"\n' + r'''
uint64_t call(std::string_view nid,uint64_t a,uint64_t b=0,uint64_t c=0){Lsx4::Translation::HleBridgeRequest r;r.integer_arguments={a,b,c};uint64_t out=123;assert(TryGuestPosixSemaphoreOperation(nid,r,out));return out;}
void waiting(uint64_t p){const auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(3);for(;;){auto sem=g_ps5_posix_semaphores.at(p);{std::lock_guard l(sem->mutex);if(sem->waiters)return;}assert(std::chrono::steady_clock::now()<deadline);std::this_thread::yield();}}
int main(){
 errno_address=mapped(errno_slot);Lsx4::Translation::HleBridgeRequest req;uint64_t result=123;
 assert(!TryGuestPosixSemaphoreOperation("unknown",req,result)&&result==123);
 Ps5PosixSemRecord record{};const auto p=mapped(record);int value=-1;const auto v=mapped(value);
 struct Timespec{int64_t seconds,nanoseconds;} time{0,0};const auto t=mapped(time);
 assert(call("pDuPEf3m4fI",p,1)==UINT64_MAX&&errno_slot==22);
 assert(call("pDuPEf3m4fI",p,0,0x80000000)==UINT64_MAX&&errno_slot==22);
 std::array<uint8_t,15> partial{};assert(call("pDuPEf3m4fI",mapped(partial))==UINT64_MAX&&errno_slot==14);
 assert(call("pDuPEf3m4fI",p,0,2)==0&&record.magic==0x09fa&&record.count==2);
 assert(call("Bq+LRV-N6Hk",p,v)==0&&value==2);
 assert(call("YCV5dGGBcCo",p)==0&&record.count==1);
 assert(call("WBWzsRifCEA",p)==0&&record.count==0);
 assert(call("WBWzsRifCEA",p)==UINT64_MAX&&errno_slot==35);
 assert(call("4SbrhCozqQU",p,0)==UINT64_MAX&&errno_slot==60);
 assert(call("w5IHyvahg-o",p,t)==UINT64_MAX&&errno_slot==60);
 time.nanoseconds=1000000000;assert(call("w5IHyvahg-o",p,t)==UINT64_MAX&&errno_slot==22);
 assert(call("w5IHyvahg-o",p,1)==UINT64_MAX&&errno_slot==14);
 auto waiter=std::async(std::launch::async,[&]{return call("YCV5dGGBcCo",p);});waiting(p);
 assert(call("cDW233RAwWo",p)==UINT64_MAX&&errno_slot==16);
 assert(call("pDuPEf3m4fI",p)==UINT64_MAX&&errno_slot==16);
 assert(call("IKP8typ0QUk",p)==0);assert(waiter.wait_for(std::chrono::seconds(3))==std::future_status::ready);
 assert(waiter.get()==0&&record.count==0&&record.waiters==0);
 auto cancel=std::async(std::launch::async,[&]{return call("YCV5dGGBcCo",p);});waiting(p);
 g_runtime.shutdown_requested=true;assert(cancel.wait_for(std::chrono::seconds(3))==std::future_status::ready);
 assert(cancel.get()==UINT64_MAX&&errno_slot==85&&canceled==1);g_runtime.shutdown_requested=false;
 assert(record.count==0&&record.waiters==0);
 assert(call("pDuPEf3m4fI",p,0,INT32_MAX)==0);
 assert(call("IKP8typ0QUk",p)==UINT64_MAX&&errno_slot==84&&record.count==INT32_MAX);
 assert(call("cDW233RAwWo",p)==0&&!record.magic);
 assert(call("YCV5dGGBcCo",p)==UINT64_MAX&&errno_slot==22);
 assert(call("pDuPEf3m4fI",p,0,1)==0);
 // Guest publication failure is not success and does not consume/produce a token.
 ranges[1].write=false;assert(call("IKP8typ0QUk",p)==UINT64_MAX&&errno_slot==14);
 assert(g_ps5_posix_semaphores.at(p)->count==1);
 assert(call("YCV5dGGBcCo",p)==UINT64_MAX&&errno_slot==14);
 assert(g_ps5_posix_semaphores.at(p)->count==1);ranges[1].write=true;
 assert(call("Bq+LRV-N6Hk",p,v)==0&&value==1);
 assert(call("cDW233RAwWo",p)==0);ResetGuestPosixSemaphores();assert(g_ps5_posix_semaphores.empty());
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-ps5-posix-sem-') as directory:
            cpp, exe = Path(directory) / 'sem.cpp', Path(directory) / 'sem.exe'
            cpp.write_text(source, encoding='utf-8')
            args = [str(cpp), f'/Fe:{exe}'] if msvc else [str(cpp), '-o', str(exe)]
            built = subprocess.run(compiler + args, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            ran = subprocess.run([str(exe)], cwd=directory, capture_output=True, text=True, timeout=20)
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)


if __name__ == '__main__':
    unittest.main()
