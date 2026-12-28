"""Real PS5 pthread key dispatch: isolation, reuse, bounded destructor lifecycle."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]


class Ps5PthreadKeys(unittest.TestCase):
    def test_production_dispatch_and_cleanup(self):
        source = r'''
#include <algorithm>
#include <array>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <memory>
#include <mutex>
#include <string_view>
#include <thread>
#include <unordered_map>
#include <vector>
constexpr unsigned LSX4_PS5_GUEST_READ=1,LSX4_PS5_GUEST_WRITE=2,LSX4_PS5_GUEST_EXECUTE=4;
constexpr int LSX4_PS5_EXECUTE_OK=0;
struct {std::mutex mutex;std::atomic<bool> shutdown_requested{};} g_runtime;
struct Range {uint64_t p;size_t n;unsigned access;};std::vector<Range> ranges;
bool HasAccessLocked(uint64_t p,uint64_t n,unsigned access){for(auto r:ranges)if(p>=r.p&&p-r.p<=r.n&&n<=r.n-(p-r.p)&&(r.access&access)==access)return true;return false;}
template<class T>uint64_t mapped(T&v,unsigned access=3){auto p=reinterpret_cast<uint64_t>(&v);ranges.push_back({p,sizeof(v),access});return p;}
uint64_t OrbisError(uint32_t v){return static_cast<uint64_t>(static_cast<int64_t>(static_cast<int32_t>(v)));}
thread_local uint64_t g_current_guest_thread_handle=1;
namespace Lsx4::Translation {struct HleBridgeRequest {std::array<uint64_t,6> integer_arguments{};};}
struct Lsx4Ps5GuestEntry {uint64_t address{},argument_count{},fs_base{},stack_base{},stack_size{};std::array<uint64_t,6> arguments{};};
struct Lsx4Ps5GuestResult {int status{};};
int executor_lsx4_ps5_runtime_execute(const Lsx4Ps5GuestEntry*,Lsx4Ps5GuestResult*);
''' + '#include "' + (ROOT / 'src/executor/ps5_desktop/pthread_keys_runtime.inl').as_posix() + '"\n' + r'''
uint64_t call(std::string_view nid,uint64_t a,uint64_t b=0){Lsx4::Translation::HleBridgeRequest r;r.integer_arguments={a,b};uint64_t result=~0ULL;assert(TryGuestPthreadKeyOperation(nid,r,result));return result;}
int callback_count=0,callback_mode=0;uint32_t callback_key=0;bool fail_callback=false;
int executor_lsx4_ps5_runtime_execute(const Lsx4Ps5GuestEntry*e,Lsx4Ps5GuestResult*){
 // This is the only test double: guest execution. The production registry,
 // collection, publication and dispatcher run unchanged.
 assert(e->argument_count==1&&e->fs_base==77&&e->stack_base==88&&e->stack_size==99);
 assert(e->address==0x1000&&e->arguments[0]==0x7777);
 assert(g_ps5_pthread_keys_mutex.try_lock());g_ps5_pthread_keys_mutex.unlock();
 assert(call("0-KXaS70xy4",callback_key)==0);++callback_count;
 if(callback_mode==1||callback_mode==2&&callback_count<2)assert(call("WrOLvHU0yQM",callback_key,0x7777)==0);
 return fail_callback ? -1 : 0;
}
int main(){
 Lsx4::Translation::HleBridgeRequest r;uint64_t out=123;
 assert(!TryGuestPthreadKeyOperation("unknown",r,out)&&out==123);
 uint32_t key=~0u;const auto p=mapped(key);ranges.push_back({0x1000,1,4});
 assert(call("mqULNdimTn0",p,0x1001)==14&&key==~0u);
 std::array<uint8_t,3> partial{};assert(call("geDaqgH9lTg",mapped(partial))==OrbisError(0x8002000e));
 assert(call("geDaqgH9lTg",0)==OrbisError(0x80020016));
 assert(call("mqULNdimTn0",p,0x1000)==0&&key==0);
 assert(call("0-KXaS70xy4",key)==0);
 assert(call("WrOLvHU0yQM",key,0xdeadbeef)==0&&call("eoht7mQOCmo",key)==0xdeadbeef);
 std::thread other([&]{g_current_guest_thread_handle=2;assert(call("0-KXaS70xy4",key)==0);assert(call("+BzXYkqYeLE",key,0x2222)==0);assert(call("eoht7mQOCmo",key)==0x2222);});other.join();
 assert(call("0-KXaS70xy4",key)==0xdeadbeef);
 assert(call("6BpEZuDT7YI",key)==0&&callback_count==0);
 assert(call("WrOLvHU0yQM",key,3)==22&&call("+BzXYkqYeLE",key,3)==OrbisError(0x80020016));
 assert(call("mqULNdimTn0",p,0x1000)==0&&key==0&&call("0-KXaS70xy4",key)==0);
 g_current_guest_thread_handle=2;assert(call("0-KXaS70xy4",key)==0);g_current_guest_thread_handle=1;
 callback_key=key;Lsx4Ps5GuestEntry entry;entry.fs_base=77;entry.stack_base=88;entry.stack_size=99;
 assert(call("WrOLvHU0yQM",key,0x7777)==0);callback_mode=2;
 assert(DrainGuestThreadKeys(1,entry,true)&&callback_count==2&&call("0-KXaS70xy4",key)==0);
 assert(call("WrOLvHU0yQM",key,0x7777)==0);callback_mode=1;callback_count=0;
 assert(DrainGuestThreadKeys(1,entry,true)&&callback_count==4&&call("0-KXaS70xy4",key)==0);
 assert(call("WrOLvHU0yQM",key,0x7777)==0);g_runtime.shutdown_requested=true;callback_count=0;
 assert(DrainGuestThreadKeys(1,entry,true)&&callback_count==0&&call("0-KXaS70xy4",key)==0);g_runtime.shutdown_requested=false;
 assert(call("WrOLvHU0yQM",key,0x7777)==0);fail_callback=true;
 assert(!DrainGuestThreadKeys(1,entry,true)&&callback_count==1&&call("0-KXaS70xy4",key)==0);
 fail_callback=false;assert(call("WrOLvHU0yQM",key,0x7777)==0);
 assert(DrainGuestThreadKeys(1,entry,false)&&callback_count==1&&call("0-KXaS70xy4",key)==0);
 // Exhaustion never overwrites caller output or admits a 257th key.
 for(unsigned i=1;i<256;++i){assert(call("mqULNdimTn0",p)==0&&key==i);}
 key=~0u;assert(call("mqULNdimTn0",p)==35&&key==~0u);
 assert(call("0-KXaS70xy4",UINT64_MAX)==0);
 ResetGuestPthreadKeys();for(const auto& k:g_ps5_pthread_keys)assert(!k.used&&k.values.empty());
 assert(call("mqULNdimTn0",p)==0&&key==0);
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-ps5-pthread-keys-') as directory:
            cpp, exe = Path(directory) / 'keys.cpp', Path(directory) / 'keys.exe'
            cpp.write_text(source, encoding='utf-8')
            args = [str(cpp), f'/Fe:{exe}'] if msvc else [str(cpp), '-o', str(exe)]
            built = subprocess.run(compiler + args, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            ran = subprocess.run([str(exe)], cwd=directory, capture_output=True, text=True, timeout=20)
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)


if __name__ == '__main__':
    unittest.main()
