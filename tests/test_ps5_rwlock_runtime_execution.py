"""Execute the production PS5 rwlock dispatcher, ownership and retirement."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]


class Ps5RwlockRuntime(unittest.TestCase):
    def test_production_dispatcher(self):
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
#include <string_view>
#include <thread>
#include <unordered_map>
#include <vector>
constexpr unsigned LSX4_PS5_GUEST_READ=1,LSX4_PS5_GUEST_WRITE=2;
constexpr size_t Ps5HleDataSize=65536,Ps5MutexObjectSize=256;
std::array<uint8_t,Ps5HleDataSize> pool{};
struct {std::mutex mutex;std::atomic<bool> shutdown_requested{};uint8_t* hle_data=pool.data();size_t next_mutex_object_offset=0;} g_runtime;
struct Range {uint64_t p;size_t n;unsigned access;};std::vector<Range> ranges;
bool HasAccessLocked(uint64_t p,uint64_t n,unsigned access){for(auto r:ranges)if(p>=r.p&&p-r.p<=r.n&&n<=r.n-(p-r.p)&&(r.access&access)==access)return true;return false;}
template<class T>uint64_t mapped(T&v,unsigned access=3){auto p=reinterpret_cast<uint64_t>(&v);ranges.push_back({p,sizeof(v),access});return p;}
bool EnsureHleDataLocked(){return true;}
uint64_t OrbisError(uint32_t v){return static_cast<uint64_t>(static_cast<int64_t>(static_cast<int32_t>(v)));}
thread_local uint64_t g_current_guest_thread_handle=1;
std::atomic<int> canceled{};bool CompletePs5GuestExecution(int){++canceled;return true;}
namespace Lsx4::Translation {struct HleBridgeRequest {std::array<uint64_t,6> integer_arguments{};};}
''' + '#include "' + (ROOT / 'src/executor/ps5_desktop/rwlock_runtime.inl').as_posix() + '"\n' + r'''
uint64_t call(std::string_view nid,uint64_t a,uint64_t b=0){Lsx4::Translation::HleBridgeRequest request;request.integer_arguments={a,b};uint64_t result=~0ULL;assert(TryGuestRwlockOperation(nid,request,result));return result;}
void wait_writer(uint64_t handle){const auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(3);for(;;){auto p=g_ps5_rwlocks.at(handle);{std::lock_guard lock(p->mutex);if(p->waiting_writers)return;}assert(std::chrono::steady_clock::now()<deadline);std::this_thread::yield();}}
int main(){
 Lsx4::Translation::HleBridgeRequest request;uint64_t result=123;
 assert(!TryGuestRwlockOperation("unknown",request,result)&&result==123);
 assert(call("6ULAa0fq4jA",0)==OrbisError(0x80020016));
 uint64_t attr=0,slot=0,other=0;auto a=mapped(attr),s=mapped(slot),o=mapped(other);
 assert(call("yOfGg-I1ZII",a)==0&&attr>1);
 assert(call("h-OifiouBd8",a,3)==OrbisError(0x80020016));
 assert(call("h-OifiouBd8",a,1)==0);
 assert(call("6ULAa0fq4jA",s,a)==0&&slot>1);
 assert(call("i2ifZ3fS2fo",a)==0&&attr==0);
 assert(call("6ULAa0fq4jA",o,a)==OrbisError(0x80020016)&&!other);
 assert(call("6ULAa0fq4jA",s)==OrbisError(0x80020010));
 assert(call("Ox9i0c7L5w0",s)==0&&call("Ox9i0c7L5w0",s)==0);
 assert(call("BB+kb08Tl9A",s)==OrbisError(0x80020010));
 assert(call("mqdNorrB+gI",s)==OrbisError(0x8002000b));
 assert(call("sIlRvQqsN2Y",s)==11); // POSIX errors are positive, not kernel codes.
 g_current_guest_thread_handle=2;
 assert(call("iGjsr1WAtI0",s)==0);assert(call("EgmLo6EWgso",s)==0);
 assert(call("XhWHn6P5R7U",s)==16&&call("+L98PIbGttk",s)==OrbisError(0x80020001));
 // Writer admission blocks new readers, but not recursion by admitted readers.
 std::promise<void> release;auto release_future=release.get_future();std::atomic<int> payload=0;
 auto writer=std::async(std::launch::async,[&]{g_current_guest_thread_handle=3;assert(call("mqdNorrB+gI",s)==0);payload=42;release_future.wait();assert(call("+L98PIbGttk",s)==0);});
 wait_writer(slot);g_current_guest_thread_handle=2;assert(call("SFxTMOfuCkE",s)==16);
 g_current_guest_thread_handle=1;assert(call("Ox9i0c7L5w0",s)==0);
 assert(call("+L98PIbGttk",s)==0&&call("+L98PIbGttk",s)==0&&call("+L98PIbGttk",s)==0);
 const auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(3);
 while(payload!=42){assert(std::chrono::steady_clock::now()<deadline);std::this_thread::yield();}
 assert(call("BB+kb08Tl9A",s)==OrbisError(0x80020010));
 assert(call("SFxTMOfuCkE",s)==16);release.set_value();writer.get();
 assert(call("mqdNorrB+gI",s)==0);
 assert(call("mqdNorrB+gI",s)==OrbisError(0x8002000b));
 assert(call("Ox9i0c7L5w0",s)==0&&call("+L98PIbGttk",s)==0);
 g_current_guest_thread_handle=2;assert(call("XhWHn6P5R7U",s)==16);
 g_current_guest_thread_handle=1;assert(call("+L98PIbGttk",s)==0);
 // Registry lease forbids destruction after admission but before lock acquisition.
 auto lease=g_ps5_rwlocks.at(slot);assert(call("BB+kb08Tl9A",s)==OrbisError(0x80020010));lease.reset();
 const auto stale=slot;assert(call("BB+kb08Tl9A",s)==0&&slot==1);
 assert(call("Ox9i0c7L5w0",s)==OrbisError(0x80020016));
 assert(call("6ULAa0fq4jA",s)==0&&slot!=stale);
 other=stale;assert(call("Ox9i0c7L5w0",o)==OrbisError(0x80020016));
 // Partial or read-only output slots never publish handles.
 std::array<uint8_t,7> partial{};auto part=mapped(partial);const auto before=g_ps5_rwlocks.size();
 assert(call("6ULAa0fq4jA",part)==OrbisError(0x8002000e)&&g_ps5_rwlocks.size()==before);
 uint64_t readonly=0;assert(call("6ULAa0fq4jA",mapped(readonly,1))==OrbisError(0x8002000e)&&!readonly);
 // Static initialization, cancellation while blocked, and clean drain.
 other=0;assert(call("Ox9i0c7L5w0",o)==0&&other>1);
 auto cancel=std::async(std::launch::async,[&]{g_current_guest_thread_handle=4;return call("mqdNorrB+gI",o);});
 wait_writer(other);g_runtime.shutdown_requested=true;
 assert(cancel.wait_for(std::chrono::seconds(3))==std::future_status::ready);
 assert(cancel.get()==OrbisError(0x80020055)&&canceled==1);
 g_runtime.shutdown_requested=false;assert(call("+L98PIbGttk",o)==0);
 assert(call("BB+kb08Tl9A",o)==0&&call("BB+kb08Tl9A",s)==0);
 ResetGuestRwlocks();assert(g_ps5_rwlocks.empty()&&g_ps5_rwlock_attributes.empty());
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-ps5-rwlock-') as directory:
            cpp, exe = Path(directory) / 'rwlock.cpp', Path(directory) / 'rwlock.exe'
            cpp.write_text(source, encoding='utf-8')
            args = [str(cpp), f'/Fe:{exe}'] if msvc else [str(cpp), '-o', str(exe)]
            built = subprocess.run(compiler + args, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            ran = subprocess.run([str(exe)], cwd=directory, capture_output=True, text=True, timeout=20)
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)


if __name__ == '__main__':
    unittest.main()
