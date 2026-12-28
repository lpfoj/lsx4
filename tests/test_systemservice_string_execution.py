"""Execute the PS4 string query body, including caller-owned output boundaries."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'funnel-arm/src/core/libraries/system/systemservice.cpp'


class SystemServiceStringTests(unittest.TestCase):
    def test_production_body(self):
        text = SOURCE.read_text(encoding='utf-8')
        start = text.index('s32 PS4_SYSV_ABI sceSystemServiceParamGetString(')
        end = text.index('\n#endif', start)
        body = text[start:end]
        program = r'''
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include <string_view>
#include <stdexcept>
using s32 = std::int32_t;
using u32 = std::uint32_t;
#define PS4_SYSV_ABI
#define LOG_INFO(...)
constexpr s32 ORBIS_OK = 0;
constexpr s32 ORBIS_SYSTEM_SERVICE_ERROR_PARAMETER = static_cast<s32>(0x80a10003u);
enum class OrbisSystemServiceParamId { Lang = 1, SystemName = 6 };
static void check(bool ok) { if (!ok) throw std::runtime_error("string output contract"); }
''' + body + r'''
int main() {
    using Id = OrbisSystemServiceParamId;
    check(sceSystemServiceParamGetString(Id::SystemName, nullptr, 100) == ORBIS_SYSTEM_SERVICE_ERROR_PARAMETER);
    std::array<char, 40> out;
    for (std::size_t size = 0; size <= 32; ++size) {
        out.fill('!');
        const auto result = sceSystemServiceParamGetString(Id::SystemName, out.data()+1, size);
        check(result == (size >= 5 ? ORBIS_OK : ORBIS_SYSTEM_SERVICE_ERROR_PARAMETER));
        check(out[0] == '!');
        if (size >= 5) check(std::strcmp(out.data()+1, "LSX4") == 0);
        if (size > 0 && size < 5) check(out[1] == '\0');
        const auto written = size == 0 ? 0 : (size >= 5 ? 5 : 1);
        for (std::size_t i = 1+written; i < out.size(); ++i) check(out[i] == '!');
    }
    for (int id : {-1, 0, 1, 7, 1000, 0x7fffffff}) {
        out.fill('!');
        check(sceSystemServiceParamGetString(static_cast<Id>(id), out.data()+1, 32) == ORBIS_SYSTEM_SERVICE_ERROR_PARAMETER);
        check(out[0] == '!' && out[1] == '\0' && out[2] == '!');
    }
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-sys-string-') as temp:
            temp = Path(temp)
            src, exe = temp / 'test.cpp', temp / 'test.exe'
            src.write_text(program, encoding='utf-8')
            flags = [str(src), '/Fe:' + str(exe)] if msvc else [str(src), '-o', str(exe)]
            build = subprocess.run(compiler + flags, env=env, cwd=temp,
                                   capture_output=True, timeout=60)
            self.assertEqual(build.returncode, 0, (build.stdout+build.stderr).decode(errors='replace'))
            subprocess.run([str(exe)], check=True, timeout=10)

    def test_ps5_and_registration_preserved(self):
        text = SOURCE.read_text(encoding='utf-8')
        self.assertIn('#if defined(LSX4_PS5_DESKTOP_PATH)\nint PS4_SYSV_ABI sceSystemServiceParamGetString()', text)
        self.assertIn('sceSystemServiceParamGetString);', text)
        header = SOURCE.with_suffix('.h').read_text(encoding='utf-8')
        self.assertIn('char* buf, std::size_t buf_size);', header)


if __name__ == '__main__':
    unittest.main()
