"""Execute the PS5 settings entry point and its real upload-cache consumer."""
from pathlib import Path
import hashlib
import json
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / 'src/executor/ps5_desktop/runtime_api.cpp'
PRESENTER = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'


class ManagedSettings(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_actual_entrypoint_controls_exact_cache_and_reports_backend_gaps(self):
        runtime, presenter = RUNTIME.read_text(), PRESENTER.read_text()
        header = (ROOT / 'src/executor/ps5_desktop/gen5_image_upload_cache.h').as_posix()
        preamble = '#include "' + header + '"\n' + r'''
#define __ANDROID__ 1
#define LSX4_PS5_DESKTOP_PATH 1
#include <atomic>
#include <cassert>
#include <mutex>
#include <string>
#include <vector>
constexpr int LSX4_PS5_EXECUTE_OK=0, LSX4_PS5_EXECUTE_INVALID_ARGUMENT=-1,
 LSX4_PS5_EXECUTE_BACKEND_NOT_READY=-4,LSX4_PS5_EXECUTE_UNSUPPORTED=-6,ANDROID_LOG_INFO=4;
enum class Ps5GuestCpuBackend {Current,FexExperimental};
std::atomic<Ps5GuestCpuBackend> g_effective_guest_cpu_backend{Ps5GuestCpuBackend::Current};
std::array<std::atomic_bool,22> g_ps5_managed_optimizations{};
std::atomic<uint64_t> g_ps5_managed_optimization_epoch{1};
struct Runtime {std::mutex mutex;uint64_t agc_cpu_texture_cache_epoch{};} g_runtime;
void ResetPs5ManagedOptimizationStats(int){}
template<class... T>void __android_log_print(T...){}
namespace Executor::Jit {
#define FLAG(Configure,Query) bool Query##State{};void Configure(bool b){Query##State=b;}bool Query(){return Query##State;}
FLAG(ConfigureFastGuestMemory,FastGuestMemoryEnabled)
FLAG(ConfigureRelaxedFpFusion,RelaxedFpFusionEnabled)
FLAG(ConfigureHostFlagM,HostFlagMEnabled)
FLAG(ConfigureHostSve2,HostSve2Enabled)
FLAG(ConfigureHostRcpc,HostRcpcEnabled)
FLAG(ConfigureGuestSpinWaitEvent,GuestSpinWaitEventEnabled)
bool tiered{},trace{};
void ConfigureTieredJit(bool a,bool b){tiered=a;trace=b;}
bool TieredJitEnabled(){return tiered;}bool JitTraceCompilationEnabled(){return trace;}
}
namespace Executor::AndroidPerformanceHint {FLAG(SetEnabled,IsEnabled)}
namespace Libraries::AudioOut {FLAG(SetManagedAudioSimdEnabled,IsManagedAudioSimdEnabled)
void ResetAudioOptimizationStats(){} }
#undef FLAG
namespace Lsx4::Ps5Desktop {
std::mutex g_mutex;
bool g_arm_gpu_fast_path_enabled=true;
struct Probe {void Append(const std::string&) {}};
struct Presenter {
 bool large_image_cache_diagnostic{},gen5_image_upload_cache_disabled{};
 std::shared_ptr<Probe> performance_probe;
 Gen5ImageUploadCache gen5_image_upload_cache;
 Gen5ImageUploadCache gen5_large_image_upload_cache{256u*1024u*1024u,16u,128u*1024u*1024u};
} g_presenter;
#define FLAG(Set,Get) bool Get##State{};void Set(bool b){Get##State=b;}bool Get(){return Get##State;}
FLAG(SetVulkanCoarseFragmentShadingEnabled,IsVulkanCoarseFragmentShadingEnabled)
FLAG(SetVulkanReadbackBatchingEnabled,IsVulkanReadbackBatchingEnabled)
FLAG(SetVulkanDriverOptimizationEnabled,IsVulkanDriverOptimizationEnabled)
FLAG(SetVulkanAsyncPipelineEnabled,IsVulkanAsyncPipelineEnabled)
FLAG(SetVulkanMobileGpuEnabled,IsVulkanMobileGpuEnabled)
#undef FLAG
void ResetVulkanReadbackBatchStats(){}
void ResetVulkanAsyncPipelineStats(){}
void ResetVulkanMobileGpuStats(){}
void SetVulkanMaxAnisotropy(uint32_t){}
'''
        functions = '\n'.join(support.block(presenter, name) for name in (
            'void SetVulkanArmGpuFastPathEnabled(', 'bool IsVulkanArmGpuFastPathEnabled('))
        upload = 'template<class Generate>\n' + support.block(presenter, 'bool UploadGen5ImageSnapshot(')
        settings = '\n'.join(support.block(runtime, name) for name in (
            '[[nodiscard]] bool Ps5ManagedOptimizationEnabled(',
            '[[nodiscard]] bool Ps5ManagedOptimizationHasBackendConsumer(',
            'std::uint32_t Ps5ManagedUnsupportedRequestedMask() noexcept {',
            'extern "C" int executor_lsx4_ps5_runtime_set_managed_optimization('))
        self.execute(preamble + functions + '\n' + upload + '\n}\n' + settings + r'''
int main(){
 using namespace Lsx4::Ps5Desktop;
 auto set=executor_lsx4_ps5_runtime_set_managed_optimization;
 assert(set(0,1)==-1&&set(22,1)==-1);
 assert(set(1,1)==0&&IsVulkanArmGpuFastPathEnabled()&&Ps5ManagedOptimizationEnabled(1));
 std::vector<uint8_t> source(4096,0x16),out(4096);Gen5ImageUploadKey key{};
 unsigned generates{};
 auto generate=[&]{++generates;for(size_t i=0;i<out.size();++i)out[i]=source[i]^0xa3;return true;};
 auto upload=[&]{return UploadGen5ImageSnapshot(g_presenter,true,key,source,out,generate);};
 assert(upload()&&upload()&&generates==1&&g_presenter.gen5_image_upload_cache.stats.hits==1);
 assert(set(1,0)==0&&!IsVulkanArmGpuFastPathEnabled()&&!Ps5ManagedOptimizationEnabled(1));
 assert(!g_presenter.gen5_image_upload_cache.RetainedBytes());
 assert(upload()&&upload()&&generates==3); // OFF really regenerates, not a flag-only switch.
 assert(set(1,1)==0&&upload()&&generates==4&&upload()&&generates==4);
 source[203]^=1;assert(upload()&&generates==5); // A hit is NEVER address/hash authority.
 for(size_t i=0;i<out.size();++i)assert(out[i]==(source[i]^0xa3));
 g_presenter.gen5_image_upload_cache_disabled=true;
 assert(upload()&&upload()&&generates==7); // Diagnostic preserve beats managed ON.
 for(int option:{7,8,9,10,11,15,16,17,18})assert(set(option,1)==0&&Ps5ManagedOptimizationEnabled(option));
 assert(IsVulkanReadbackBatchingEnabled()&&IsVulkanDriverOptimizationEnabled());
 assert(IsVulkanAsyncPipelineEnabled()&&IsVulkanMobileGpuEnabled());
 assert(set(5,1)==0&&Executor::Jit::tiered&&Executor::Jit::trace);
 assert(set(4,0)==0&&!Executor::Jit::tiered&&!Executor::Jit::trace);
 for(int option:{3,20,21})assert(set(option,1)==-6&&set(option,0)==0&&!Ps5ManagedOptimizationEnabled(option));
 // Java configures Current switches before backend selection. Switching to
 // FEX must reveal unsupported requests, not silently call them FEX features.
 for(int option:{4,5,13,14,19})assert(set(option,1)==0);
 assert(!Ps5ManagedUnsupportedRequestedMask());
 g_effective_guest_cpu_backend=Ps5GuestCpuBackend::FexExperimental;
 uint32_t expected{};
 for(int option:{4,5,13,14,19}){
  expected|=1u<<option;assert(!Ps5ManagedOptimizationHasBackendConsumer(option));
  assert(set(option,1)==-6&&set(option,0)==0);
 }
 assert(Ps5ManagedUnsupportedRequestedMask()==expected);
 for(int option:{1,7,8,9,10,11,15,16,17,18})assert(Ps5ManagedOptimizationHasBackendConsumer(option));
 for(int option:{16,17,18})assert(set(option,0)==-4&&set(option,1)==0);
}
''')

    def test_default_on_graphics_controls_reach_full_pipeline_key_before_use(self):
        text = PRESENTER.read_text()

        start = text.index('    presenter.final_graphics_artifact_optimization =')
        final = text[start:text.index(';', start)+1]
        start = text.index('    presenter.graphics_pipeline_bundle_diagnostic=')
        pipeline = text[start:text.index(';', start)+1]
        self.execute(r'''
#include <cassert>
#include <string_view>
bool g_async_pipeline_enabled{},g_driver_optimization_enabled{},explicit_shader{},explicit_bundle{};
bool Ps5TitleScopedDiagnosticEnabled(std::string_view name){return name=="diag-ps5-shader-compile-opt-scoped"?explicit_shader:explicit_bundle;}
struct {bool final_graphics_artifact_optimization{},graphics_pipeline_bundle_diagnostic{},draw_resource_recycling{};} presenter;
void refresh(){
''' + final + '\n' + pipeline + r'''
}
int main(){
 for(bool driver:{false,true})for(bool async:{false,true})for(bool explicit_mode:{false,true}){
  g_driver_optimization_enabled=driver;g_async_pipeline_enabled=async;
  explicit_shader=explicit_bundle=explicit_mode;refresh();
  assert(presenter.final_graphics_artifact_optimization==(async||explicit_mode));
  assert(presenter.graphics_pipeline_bundle_diagnostic==(driver||async||explicit_mode));
 }
}
''')
        graphics = support.block(text, 'bool ExecuteVulkanGen5Graphics(')
        self.assertIn('presenter.graphics_pipeline_bundle_diagnostic && !presenter.permanently_failed', graphics)
        self.assertIn('!presenter.render_capture && !presenter.gpu_validation_scope.Selects(', graphics)
        self.assertLess(graphics.index('MakeGen5GraphicsPipelineKey('),
                        graphics.index('pipeline_bundle = presenter.graphics_pipeline_bundles.Find('))
        self.assertIn('final_artifacts.Ready()', graphics)
        self.assertIn('SetGen5GraphicsPipelineArtifactPolicy(bundle_key, final_artifacts.Ready())', graphics)

    def test_fex_isa_is_already_wired_and_current_only_hud_is_not_fex_coverage(self):
        runtime = RUNTIME.read_text()
        preflight = runtime[runtime.index('preflight.cpu_tuning ='):runtime.index('if (!Executor::Fex::Preflight(preflight))')]
        for query in ('HostFlagMEnabled()', 'HostRcpcEnabled()', 'HostSve2EnabledForWidth(16)'):
            self.assertIn(query, preflight)
        self.assertIn('preflight.host_isa_feature_mask &=', preflight)
        self.assertIn('Ps5ManagedOptimizationHasBackendConsumer(4) &&', runtime)
        self.assertIn('Ps5ManagedOptimizationHasBackendConsumer(5) &&', runtime)
        self.assertIn('managedUnsupportedRequestedMask', runtime)
        activity = (ROOT/'android-app/app/src/main/java/app/lsx4/android/MainActivity.java').read_text()
        self.assertLess(activity.index('            applyManagedOptimizations();'),
                        activity.index('            applyGuestCpuBackendSelection();'))
        self.assertIn('finalResults[option] = -6;', activity)

    def test_complete_ps4_presenter_is_unchanged_against_frozen_9118_control(self):
        candidate = ROOT.parent/'tlou-gold-vivo-20261006/native-candidates/sons-depth-epoch-flow-20261020'
        before = candidate/'source-frozen/src/executor/ps5_desktop/vulkan_presenter.cpp'
        if not before.exists():
            self.skipTest('Frozen 9118 source control is local to the Vivo workspace')
        expected = json.loads((candidate/'source-inputs-before.json').read_text())
        self.assertEqual(hashlib.sha256(before.read_bytes()).hexdigest(),
                         expected['src/executor/ps5_desktop/vulkan_presenter.cpp'])
        compiler, env, msvc = support.compiler_command()
        outputs = []
        with tempfile.TemporaryDirectory(prefix='lsx4-managed-ps4-control-') as directory:
            cpp = Path(directory)/'control.cpp'
            for path in (before, PRESENTER):
                text = re.sub(r'^\s*#include[^\n]*', '', path.read_text(), flags=re.M)
                text = text.replace('__LINE__', 'CONTROL_SOURCE_LINE')
                cpp.write_text('#define __ANDROID__ 1\n' + text)
                args = ['/EP', str(cpp)] if msvc else ['-E', '-P', str(cpp)]
                result = subprocess.run(compiler+args, cwd=directory, env=env,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
                outputs.append(re.findall(r'\w+|[^\s]', result.stdout))
        self.assertEqual(outputs[0], outputs[1], 'The complete compiled PS4 presenter branch changed')


if __name__ == '__main__':
    unittest.main()
