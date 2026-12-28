import unittest
import subprocess
import tempfile
from pathlib import Path
from test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
VK = ROOT / 'funnel-arm/src/video_core/renderer_vulkan'

class ExactDirtyUploadDiagnostic(unittest.TestCase):
    def test_execute_production_policy_preserves_all_other_fields(self):
        text = (VK / 'vk_capability_profile.h').read_text(encoding='utf-8')
        function = 'constexpr MemoryPolicy ApplyExactDirtyUploadDiagnostic' + text.split(
            'constexpr MemoryPolicy ApplyExactDirtyUploadDiagnostic', 1)[1].split('\n}', 1)[0] + '\n}'
        source = '''
#include <cassert>
enum class UploadReservationMode {FullSpan, ExactDirtyRanges};
enum class UploadReservationScope {CaptureBoundaryOnly, AllCpuDirtyUploads};
struct MemoryPolicy {
    unsigned long long preferred_large_heap_block_size=123;
    unsigned budget_accounting=9, residency_retirement=8, bda_page_table=7;
    UploadReservationMode upload_reservation;
    UploadReservationScope upload_reservation_scope;
};
''' + function + '''
int main() {
  for(int mode=0;mode<2;++mode) for(int scope=0;scope<2;++scope) {
    MemoryPolicy original{};
    original.upload_reservation=static_cast<UploadReservationMode>(mode);
    original.upload_reservation_scope=static_cast<UploadReservationScope>(scope);
    for(bool enabled : {false,true}) {
      const auto result=ApplyExactDirtyUploadDiagnostic(original,enabled);
      assert(result.preferred_large_heap_block_size==123 && result.budget_accounting==9);
      assert(result.residency_retirement==8 && result.bda_page_table==7);
      assert(result.upload_reservation==(enabled?UploadReservationMode::ExactDirtyRanges:original.upload_reservation));
      assert(result.upload_reservation_scope==(enabled?UploadReservationScope::AllCpuDirtyUploads:original.upload_reservation_scope));
    }
  }
}
'''
        source = '#include <initializer_list>\n' + source
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-upload-policy-') as directory:
            cpp, exe = Path(directory)/'test.cpp', Path(directory)/'test.exe'
            cpp.write_text(source)
            args = [str(cpp),f'/Fe:{exe}'] if msvc else [str(cpp),'-o',str(exe)]
            result = subprocess.run(compiler+args,cwd=directory,env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            subprocess.run([str(exe)],check=True,capture_output=True,text=True)

    def test_override_only_changes_reservation_fields_when_opted_in(self):
        text = (VK / 'vk_capability_profile.h').read_text(encoding='utf-8')
        body = text.split('constexpr MemoryPolicy ApplyExactDirtyUploadDiagnostic', 1)[1].split('\n}', 1)[0]
        self.assertIn('if (requested)', body)
        self.assertIn('return policy;', body)
        self.assertEqual(body.count('policy.'), 2)
        self.assertIn('UploadReservationMode::ExactDirtyRanges', body)
        self.assertIn('UploadReservationScope::AllCpuDirtyUploads', body)

    def test_marker_is_scoped_and_ps5_stays_excluded(self):
        text = (VK / 'vk_instance.cpp').read_text(encoding='utf-8')
        start = text.index('capability_profile.memory_policy = ApplyExactDirtyUploadDiagnostic')
        self.assertTrue(text[:start].rstrip().endswith('#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)'))
        body = text[start:text.index('#endif', start)]
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled', body)
        self.assertNotIn('CUSA', body)

    def test_uses_existing_fail_closed_ownership_transaction(self):
        text = (ROOT / 'funnel-arm/src/video_core/buffer_cache/buffer_cache.cpp').read_text(encoding='utf-8')
        body = text.split('BufferCache::BufferSyncResult BufferCache::SynchronizeBuffer', 1)[1]
        self.assertLess(body.index('memory_tracker->MeasureUploadRanges'), body.index('memory_tracker->ForEachUploadRange('))
        for required in ('sparse_upload_plan_changed', 'upload_range_overflow',
                         'MaxSnapshotTransactionAttempts = 64', 'reserved_upload_capacity'):
            self.assertIn(required, body)

if __name__ == '__main__':
    unittest.main()
