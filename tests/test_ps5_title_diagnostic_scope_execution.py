"""Execute real title parsing and the presenter diagnostic gate with fake file input."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]

class TitleDiagnosticScope(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_real_parser_empty_wrong_title_readiness_and_path_rejection(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        parser = execution.block(source, 'bool Ps5MarkerAppliesToTitle(')
        parser = parser.replace('std::fopen(path, "rb")', 'OpenMarker(path)')
        gate = execution.block(source, 'bool Ps5TitleScopedDiagnosticEnabled(')
        self.execute(r'''
#include <atomic>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <string>
#include <string_view>
''' + '#include "' + (ROOT/'src/executor/ps5_desktop/ps5_gameplay_preset.h').as_posix() + '"\n' + r'''
using Lsx4::Ps5Desktop::BuiltinPs5GameplaySwitchEnabled;
std::atomic<bool> g_ps5_marker_title_ready{false};
std::string g_ps5_marker_title="PPSA28997_00";
std::string content;
bool exists=true;
unsigned opens=0;
FILE* OpenMarker(const char* path) {
 ++opens;
 assert(std::string(path)=="/data/user/0/app.lsx4.android/files/lsx4-home/diag-ps5-color-gpu-retile-scoped");
 if(!exists)return nullptr;
 auto* file=std::tmpfile();assert(file);
 assert(std::fwrite(content.data(),1,content.size(),file)==content.size());
 std::rewind(file);return file;
}
''' + parser + '\n' + gate + r'''
int main() {
 const auto* marker="diag-ps5-color-gpu-retile-scoped";
 content="PPSA28997";
 assert(!Ps5TitleScopedDiagnosticEnabled(marker)&&opens==0);
 g_ps5_marker_title_ready=true;
 for(const char* invalid:{"x", "diag-ps5-../bad", "diag-ps5-\\bad"}) {
  auto before=opens;assert(!Ps5TitleScopedDiagnosticEnabled(invalid)&&opens==before);
 }
 assert(!Ps5TitleScopedDiagnosticEnabled(nullptr));
 for(const char* empty:{"", " \t\r\n,;"}) {
  content=empty;assert(!Ps5TitleScopedDiagnosticEnabled(marker));
 }
 content="PPSA21564";assert(!Ps5TitleScopedDiagnosticEnabled(marker));
 content="PPSA28997";assert(Ps5TitleScopedDiagnosticEnabled(marker));
 content="PPSA21564, PPSA28997;PPSA03061";assert(Ps5TitleScopedDiagnosticEnabled(marker));
 g_ps5_marker_title="PPSA02929_00";assert(!Ps5TitleScopedDiagnosticEnabled(marker));
 g_ps5_marker_title="";assert(!Ps5TitleScopedDiagnosticEnabled(marker));
 g_ps5_marker_title="PPSA28997";exists=false;assert(!Ps5TitleScopedDiagnosticEnabled(marker));
}
''')

if __name__ == '__main__':
    unittest.main()
