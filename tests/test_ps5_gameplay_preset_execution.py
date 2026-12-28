"""Execute the shipping preset with no files, private package or saved preferences."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT/'src/executor/ps5_desktop/ps5_gameplay_preset.h'


class Ps5GameplayPreset(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_complete_qualified_combination_without_files_and_other_titles_unchanged(self):
        self.execute('#include "'+HEADER.as_posix()+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main() {
 assert(SonsGameplayPresetSwitches.size()==80);
 for(auto name:SonsGameplayPresetSwitches) {
  assert(BuiltinPs5GameplaySwitchEnabled("PPSA28997",name));
  for(auto other:{"", "LOCAL", "PPSA21564", "PPSA02929", "PPSA03061",
                  "CUSA28997", "PPSA289970", "PPSA28997_00", "ppsa28997"})
   assert(!BuiltinPs5GameplaySwitchEnabled(other,name));
 }
 for(auto required:{"diag-ps5-full-gen5-graphics", "diag-ps5-protected-output-scoped",
     "diag-ps5-queued-output-flow-scoped", "diag-ps5-resident-attachment-flow-scoped",
     "diag-ps5-reference-combat-flow-scoped", "diag-ps5-reference-memory-combination-scoped",
     "diag-ps5-claude-resident-model-scoped", "diag-ps5-apr-local-read-scoped",
     "diag-ps5-frame-queue-budget-scoped", "diag-ps5-frame-buffer-recycler-scoped",
     "diag-ps5-readonly-allocation-recycler-scoped", "diag-ps5-retired-image-memory-scoped",
     "diag-ps5-reference-allocation-capacity-scoped"})
  assert(BuiltinPs5GameplaySwitchEnabled("PPSA28997",required));
 for(auto excluded:{"diag-ps5-missing-test-assets-scoped", "diag-ps5-captured-snapshot-proof-scoped",
     "diag-ps5-gpu-detile-verify", "diag-ps5-stage-timing", "diag-ps5-render-capture",
     "diag-ps5-rip-probe-spec", "diag-ps5-no-persistent-cache",
     "diag-ps5-claude-resident-sync-flip-scoped", "diag-ps5-claude-resident-no-prefix-tail-scoped",
     "diag-ps5-claude-resident-compute-scoped", "diag-ps5-claude-resident-async-compute-scoped",
     "diag-ps5-render-scale-half-scoped", "diag-ps5-render-scale-third-scoped"})
  assert(!BuiltinPs5GameplaySwitchEnabled("PPSA28997",excluded));
}
''')

    def test_actual_runtime_gate_enables_every_preset_without_private_file_access(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        parser=execution.block(source,'bool Ps5MarkerAppliesToTitle(').replace('std::fopen(path, "rb")','OpenMarker(path)')
        gate=execution.block(source,'bool Ps5TitleScopedDiagnosticEnabled(')
        uncached=execution.block(source,'bool Ps5TitleScopedDiagnosticEnabledUncached(const char* const marker_name)')
        self.execute('#include "'+HEADER.as_posix()+'"\n'+r'''
#include <atomic>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <string>
using Lsx4::Ps5Desktop::BuiltinPs5GameplaySwitchEnabled;
std::atomic<bool> g_ps5_marker_title_ready{false};
std::string g_ps5_marker_title="PPSA28997";
unsigned opens{};
FILE* OpenMarker(const char*) { ++opens; return nullptr; }
''' + parser + '\n' + gate + '\n' + uncached + r'''
int main(){
 const auto* model="diag-ps5-claude-resident-model-scoped";
 assert(!Ps5TitleScopedDiagnosticEnabled(model)&&opens==0);
 assert(!Ps5TitleScopedDiagnosticEnabledUncached(model)&&opens==0);
 g_ps5_marker_title_ready=true;
 for(auto option:Lsx4::Ps5Desktop::SonsGameplayPresetSwitches) {
  assert(Ps5TitleScopedDiagnosticEnabled(option.data()));
  assert(Ps5TitleScopedDiagnosticEnabledUncached(option.data()));
 }
 assert(opens==0);
 for(auto invalid:{"x", "diag-ps5-../bad", "diag-ps5-\\bad"})
  assert(!Ps5TitleScopedDiagnosticEnabled(invalid));
 assert(!Ps5TitleScopedDiagnosticEnabled(nullptr)&&opens==0);
 for(auto other:{"PPSA21564","PPSA02929","PPSA03061","CUSA00000","LOCAL",""}) {
  g_ps5_marker_title=other;
  assert(!Ps5TitleScopedDiagnosticEnabled(model));
  assert(!Ps5TitleScopedDiagnosticEnabledUncached(model));
 }
}
''')

    def test_renderer_loader_and_global_switch_consumers_use_same_title_policy(self):
        runtime=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        graphics=execution.block(runtime,'bool UseFullGen5Graphics(')
        self.assertIn('BuiltinPs5GameplaySwitchEnabled(',graphics)
        self.assertLess(graphics.index('BuiltinPs5GameplaySwitchEnabled('),graphics.index('std::getenv('))
        self.assertIn('"sons-resident-v1"',runtime)
        self.assertIn('developer-markers-required=0 user-settings-unchanged=1',runtime)
        caller=execution.block(runtime,'void PrepareSonsNativeFullscreenCallerImage(')
        self.assertIn('g_ps5_marker_title_ready.load',caller)
        self.assertIn('BuiltinPs5GameplaySwitchEnabled(',caller)
        presenter=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        for selector in ('gpu-detile','compute-gpu-detile','retired-buffer-pool',
                         'attachment-snapshots','vertex-fetch-prefix','index-snapshot'):
            self.assertIn('g_pipeline_cache_title, "diag-ps5-'+selector+'")',presenter)
        self.assertIn('presenter.stage_timing_diagnostic||requested_gpu_detile_probe||requested_compute_detile_probe',presenter)

    def test_preset_has_no_storage_preferences_driver_or_resolution_overwrite(self):
        policy=HEADER.read_text()
        for forbidden in ('std::filesystem','fopen','fstream','setenv','MutableProfile',
                          'SharedPreferences','settings.put','PS5_FULL_GEN5_GRAPHICS='):
            self.assertNotIn(forbidden,policy)

        budget=(ROOT/'src/executor/ps5_desktop/gen5_frame_resource_budget.h').read_text()
        self.assertIn('total>=20u*GiB&&available>=12u*GiB',budget)


if __name__=='__main__':
    unittest.main()
