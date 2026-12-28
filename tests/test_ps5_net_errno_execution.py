"""Preserve the offline socket ABI exercised by Sparta's FMOD guest.

An Oct-13 device A/B replacing positive errno with an SCE error caused a
socket/reconnect loop before rendering. Keep the return and errno distinct.
"""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]


class Ps5NetErrnoExecution(unittest.TestCase):
    def test_actual_dispatch_error_channels(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        start = source.index('    if (symbol == "PIWqhn9oSxc" ||')
        end = source.index('    if (symbol == "HQOwnfMGipQ")', start)
        body = source[start:end]
        program = r'''
#include <cstdint>
#include <iostream>
#include <stdexcept>
#include <string_view>
std::uint64_t scratch=0x1000, last_address=0, last_offset=0;
std::int32_t stored=0;
unsigned writes=0;
std::uint64_t CurrentThreadTlsScratch(std::uint64_t offset) {
    last_offset=offset; return scratch;
}
bool TryWriteGuestValue(std::uint64_t address, std::int32_t value) {
    last_address=address; stored=value; ++writes; return true;
}
std::uint64_t OrbisError(std::uint32_t value) {
    return static_cast<std::uint64_t>(static_cast<std::int64_t>(static_cast<std::int32_t>(value)));
}
bool Dispatch(std::string_view symbol, std::uint64_t& result) {
BODY
    return false;
}
void require(bool ok) { if(!ok) throw std::runtime_error("libSceNet error ABI mismatch"); }
int main() {
    for(auto nid: {"PIWqhn9oSxc", "beRjXBn-z+o", "9wO9XrMsNhc"}) {
        const auto expected=std::string_view(nid)=="PIWqhn9oSxc" ? 0x80410123u : 0x80410139u;
        std::uint64_t result=0;
        writes=0; scratch=0x1000; stored=0;
        require(Dispatch(nid,result));
        require(result==OrbisError(expected));
        require(static_cast<std::uint32_t>(stored)==(expected & 255u));
        require(writes==1 && last_address==scratch && last_offset==0x50);
        // Missing guest TLS must not fabricate a pointer or write through null.
        writes=0; scratch=0; stored=0;
        require(Dispatch(nid,result) && result==OrbisError(expected));
        require(writes==0 && stored==0);
    }
    std::uint64_t unchanged=0x1234;
    require(!Dispatch("other",unchanged) && unchanged==0x1234);
    std::cout<<"PASS PS5 sceNet error/TLS ABI, no libc errno writes\n";
}
'''.replace('BODY', body)
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='ps5-net-errno-') as tmp:
            directory = Path(tmp)
            src = directory / 'probe.cpp'
            exe = directory / ('probe.exe' if os.name == 'nt' else 'probe')
            src.write_text(program)
            args = compiler + [str(src), '/Fe:' + str(exe)] if msvc else compiler + [str(src), '-o', str(exe)]
            compiled = subprocess.run(args, cwd=tmp, env=env, capture_output=True, text=True, timeout=120)
            self.assertEqual(compiled.returncode, 0, compiled.stdout + compiled.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn('PASS PS5 sceNet', run.stdout)


if __name__ == '__main__':
    unittest.main()
