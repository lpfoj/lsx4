"""Execute the production per-process startup opt-in without shared preference mutations."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]
class ScopedTiering(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute
    def test_real_startup_scope_and_dependency_order(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        body=execution.block(source,'void ConfigureSonsScopedTieringBeforeGuest(')
        for requested in (0,1,2):
            self.execute(r'''
#include <atomic>
#include <cassert>
#include <string_view>
#include <vector>
unsigned depth=0;auto& g_ps5_execution_depth=depth;
std::atomic<bool> g_ps5_marker_title_ready{true};
enum class Ps5GuestCpuBackend{Current,FexExperimental};
std::atomic<Ps5GuestCpuBackend>g_effective_guest_cpu_backend{Ps5GuestCpuBackend::Current};
bool tiered=false,trace=false;std::vector<unsigned>calls;
namespace Executor::Jit{bool TieredJitEnabled(){return tiered;}bool JitTraceCompilationEnabled(){return trace;}}
namespace Lsx4::Ps5Desktop{bool Ps5TitleScopedDiagnosticEnabled(const char* s){
 return std::string_view(s)=="diag-ps5-tiered-jit-scoped"?REQUESTED==1:REQUESTED==2;}}
int executor_lsx4_ps5_runtime_set_managed_optimization(int option,int enabled){
 assert(enabled==1);calls.push_back(option);if(option==4)tiered=true;else{assert(option==5&&tiered);trace=true;}return 0;}
''' .replace('REQUESTED',str(requested))+body+r'''
int main(){
 ConfigureSonsScopedTieringBeforeGuest("");ConfigureSonsScopedTieringBeforeGuest("PPSA02929");
 depth=1;ConfigureSonsScopedTieringBeforeGuest("PPSA28997");depth=0;
 g_ps5_marker_title_ready=false;ConfigureSonsScopedTieringBeforeGuest("PPSA28997");g_ps5_marker_title_ready=true;
 g_effective_guest_cpu_backend=Ps5GuestCpuBackend::FexExperimental;ConfigureSonsScopedTieringBeforeGuest("PPSA28997");
 g_effective_guest_cpu_backend=Ps5GuestCpuBackend::Current;assert(calls.empty());
 ConfigureSonsScopedTieringBeforeGuest("PPSA28997");
 assert(tiered==(REQUESTED!=0));assert(trace==(REQUESTED==2));
 const auto count=calls.size();ConfigureSonsScopedTieringBeforeGuest("PPSA28997");assert(calls.size()==count);
}
'''.replace('REQUESTED',str(requested)))
        for call in ('ConfigureSonsScopedTieringBeforeGuest(title);',
                     'ConfigureSonsScopedTieringBeforeGuest(configured_artifact_title);'):
            position=source.index(call)
            self.assertGreater(source.rfind('#if defined(__ANDROID__) && defined(LSX4_PS5_DESKTOP_PATH)',0,position),source.rfind('#endif',0,position))

if __name__=='__main__':unittest.main()
