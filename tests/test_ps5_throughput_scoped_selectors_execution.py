"""Execute the actual copy-lease/image-allocation experiment selectors and scope gate."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class ThroughputScopedSelectors(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_real_android_selectors_do_not_leak_to_other_titles(self):
        runtime = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        presenter = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        parser = execution.block(runtime, 'bool Ps5MarkerAppliesToTitle(')
        parser = parser.replace('std::fopen(path, "rb")', 'OpenMarker(path)')
        gate = execution.block(runtime, 'bool Ps5TitleScopedDiagnosticEnabled(')
        lease = execution.block(runtime, 'bool Ps5GpuCopyLeaseSelected(')
        pool = execution.block(presenter, 'bool Gen5GraphicsImagePoolEnabled(')
        self.execute(r'''
#define __ANDROID__ 1
#include <atomic>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <string>
#include <string_view>
std::atomic<bool> g_ps5_marker_title_ready{false};
std::string g_ps5_marker_title="PPSA28997_00",content;
bool exists=true;
unsigned opens=0;
FILE* OpenMarker(const char* path) {
 ++opens;
 const std::string name=path;
 assert(name=="/data/user/0/app.lsx4.android/files/lsx4-home/diag-ps5-gpu-copy-lease-scoped" ||
        name=="/data/user/0/app.lsx4.android/files/lsx4-home/diag-ps5-graphics-image-pool-scoped");
 if(!exists)return nullptr;
 auto* file=std::tmpfile();assert(file);
 assert(std::fwrite(content.data(),1,content.size(),file)==content.size());
 std::rewind(file);return file;
}
''' + parser + '\nnamespace Lsx4::Ps5Desktop {\n' + gate + '\n}\n' + lease +
            '\nnamespace Lsx4::Ps5Desktop {\n' + pool + '\n}\n' + r'''
int main() {
 using Lsx4::Ps5Desktop::Gen5GraphicsImagePoolEnabled;
 content="PPSA28997";
 assert(!Ps5GpuCopyLeaseSelected(false)&&!Gen5GraphicsImagePoolEnabled(false)&&opens==0);
 g_ps5_marker_title_ready=true;
 assert(Ps5GpuCopyLeaseSelected(false)&&Gen5GraphicsImagePoolEnabled(false));
 for(const char* other:{"PPSA02929","PPSA03061","PPSA21564","CUSA03173",""}) {
  g_ps5_marker_title=other;
  assert(!Ps5GpuCopyLeaseSelected(false)&&!Gen5GraphicsImagePoolEnabled(false));
 }
 g_ps5_marker_title="PPSA28997_00";
 for(const char* empty:{""," \t\n,;","PPSA289970","PPSA02929"}) {
  content=empty;assert(!Ps5GpuCopyLeaseSelected(false)&&!Gen5GraphicsImagePoolEnabled(false));
 }
 content="PPSA28997";exists=false;
 assert(!Ps5GpuCopyLeaseSelected(false)&&!Gen5GraphicsImagePoolEnabled(false));
 // Preserve historical explicit controls; this does not enable them on device.
 const auto before=opens;
 assert(Ps5GpuCopyLeaseSelected(true)&&Gen5GraphicsImagePoolEnabled(true)&&opens==before);
}
''')
        copy = execution.block(runtime, 'static bool CopyLeaseEnabled(')
        self.assertIn('Ps5GpuCopyLeaseSelected(', copy)
        refresh = execution.block(presenter, 'void RefreshGen5ResidentDiagnostics(Presenter& presenter) {')
        self.assertIn('graphics_image_pool_diagnostic=Gen5GraphicsImagePoolEnabled(', refresh)

    def test_non_android_retains_original_legacy_selection(self):
        runtime = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        presenter = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        functions = execution.block(runtime, 'bool Ps5GpuCopyLeaseSelected(')
        functions += '\n' + execution.block(presenter, 'bool Gen5GraphicsImagePoolEnabled(')
        self.execute('#include <cassert>\n' + functions + r'''
int main() {
 assert(!Ps5GpuCopyLeaseSelected(false)&&Ps5GpuCopyLeaseSelected(true));
 assert(!Gen5GraphicsImagePoolEnabled(false)&&Gen5GraphicsImagePoolEnabled(true));
}
''')


if __name__ == '__main__': unittest.main()
