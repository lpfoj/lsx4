"""Execute old/new production emitters and compare guest bytes, not just strings."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]

def emitter(source, namespace):
    enum = 'enum class GuestInlineTimeKind' + source.split('enum class GuestInlineTimeKind',1)[1].split('};',1)[0] + '};'
    body = 'static void EmitGuestInlineTimePrefix' + source.split('static void EmitGuestInlineTimePrefix',1)[1].split('u64 GetAndroidX64HleStub(',1)[0]
    return 'namespace '+namespace+' {\n'+enum+'\nstatic std::atomic<u32> g_guest_inline_time_stub_logs{100};\n'+body+'\n}\n'

class TscEmitterExecution(unittest.TestCase):
    def test_legacy_bytes_and_scoped_architectural_pair(self):
        legacy = subprocess.check_output(['git','-C',str(ROOT/'funnel-arm'),'show',
            '132e59d918130ebf9bb42780ef5024828b68036f:src/core/aerolib/stubs.cpp'], text=True)
        current = (ROOT/'funnel-arm/src/core/aerolib/stubs.cpp').read_text()
        header = (ROOT/'funnel-arm/src/core/libraries/kernel/guest_time_page.h').as_posix()
        source = r'''
#include <atomic>
#include <cassert>
#include <cstring>
#include <vector>
#include <string_view>
#include <cstdint>
#include <initializer_list>
using u8=std::uint8_t; using u32=std::uint32_t; using u64=std::uint64_t;
#define ANDROID_LOG_INFO 4
int __android_log_print(int,const char*,const char*,...) { return 0; }
u64 executor_live_guest_inline_hle_poll_address() { return 0x12340000; }
''' + '#include "'+header+'"\n' + r'''
static Libraries::Kernel::GuestTimePage::Page page{};
static bool opt_in=false;
namespace Libraries::Kernel::Dev {
u64 GetGuestTimePageAddress() { return reinterpret_cast<u64>(&page); }
bool ArchitecturalTscEnabled() { return opt_in; }
}
''' + emitter(legacy,'old') + emitter(current,'now') + r'''
template<class Kind, class Emitter> std::vector<u8> bytes(Kind kind, Emitter emit) {
    std::vector<u8> out(2048); std::size_t cursor=0; std::vector<std::size_t> jumps;
    emit(out.data(),cursor,kind,jumps,"test",0); out.resize(cursor); return out;
}
int main() {
    for (u64 frequency : {19200000ULL,24000000ULL,1000000000ULL}) {
        page.tsc_frequency=frequency; page.tsc_shift=0;
        for (u64 hz=frequency; hz<1000000000ULL; hz<<=1) ++page.tsc_shift;
        opt_in=false;
        for (unsigned k=0; k<=8; ++k) {
            auto before=bytes(static_cast<old::GuestInlineTimeKind>(k),old::EmitGuestInlineTimePrefix);
            auto after=bytes(static_cast<now::GuestInlineTimeKind>(k),now::EmitGuestInlineTimePrefix);
            assert(before==after);
        }
        auto raw=bytes(old::GuestInlineTimeKind::TscFrequency,old::EmitGuestInlineTimePrefix);
        opt_in=true;
        auto proc=bytes(now::GuestInlineTimeKind::ProcessCounterFrequency,now::EmitGuestInlineTimePrefix);
        assert(raw==proc);
        auto tsc=bytes(now::GuestInlineTimeKind::TscFrequency,now::EmitGuestInlineTimePrefix);
        u64 immediate=0; std::memcpy(&immediate,tsc.data()+tsc.size()-9,8);
        assert(immediate==(frequency<<page.tsc_shift));
        for(unsigned k : {1u,2u,3u,6u,7u,8u}) {
            assert(bytes(static_cast<old::GuestInlineTimeKind>(k),old::EmitGuestInlineTimePrefix)==
                   bytes(static_cast<now::GuestInlineTimeKind>(k),now::EmitGuestInlineTimePrefix));
        }
        auto old_read=bytes(old::GuestInlineTimeKind::ReadTsc,old::EmitGuestInlineTimePrefix);
        auto new_read=bytes(now::GuestInlineTimeKind::ReadTsc,now::EmitGuestInlineTimePrefix);
        assert(old_read.size()==new_read.size()+(page.tsc_shift?4:0));
    }
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-tsc-emitter-') as directory:
            cpp, exe = Path(directory)/'test.cpp', Path(directory)/'test.exe'
            cpp.write_text(source)
            args = [str(cpp),f'/Fe:{exe}'] if msvc else [str(cpp),'-o',str(exe)]
            result = subprocess.run(compiler+args,cwd=directory,env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            subprocess.run([str(exe)],check=True,capture_output=True,text=True)

if __name__ == '__main__': unittest.main()
