"""Execute PS5 preset loading/cache identity and check its pre-launch boundary."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5CurrentCpuProfileTests(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_real_profile_loader_and_cache_isolation(self):
        header = (ROOT / 'src/executor/ps5_desktop/current_cpu_profile.h').as_posix()
        self.execute('#include "' + header + '"\n' + r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
using namespace Executor::CpuTuning;
int main() {
    const auto baseline = Get();
    auto missing = ReadCurrentCpuProfile("missing");
    assert(!missing.loaded && missing.values.fast_memory == FastMemoryMode::Safe);
    assert(CurrentCpuCacheIdentity(123, missing) == 123);
    assert(!ReadCurrentCpuProfile({}).loaded);
    std::filesystem::create_directories("profile/runtime-config");
    const auto write = [](const char* text) {
        std::ofstream("profile/runtime-config/android-cpu-tuning-v1.ini") << text;
    };
    write("# title_id=PPSA21564\npreset=0\nexecution_mode=1\njit_block_size=0\natomics=0\nfast_memory=0\n");
    const auto compatibility = ReadCurrentCpuProfile("profile");
    assert(compatibility.loaded && compatibility.values.preset == Preset::Compatibility);
    assert(compatibility.values.execution_mode == ExecutionMode::IrJit);
    assert(compatibility.values.atomics == AtomicMode::Strict);
    assert(compatibility.values.jit_block_size == BlockSizeMode::Safe);
    assert(HashProfile(Get()) == HashProfile(baseline)); // reading cannot mutate live state
    write("preset=1\njit_block_size=1\natomics=1\n");
    const auto balanced = ReadCurrentCpuProfile("profile");
    assert(balanced.loaded && balanced.values.preset == Preset::Balanced);
    assert(CurrentCpuCacheIdentity(123, balanced) != 123);
    assert(CurrentCpuCacheIdentity(123, balanced) != CurrentCpuCacheIdentity(123, compatibility));
    assert(CurrentCpuCacheIdentity(123, balanced) != CurrentCpuCacheIdentity(124, balanced));
    assert(CurrentCpuCacheIdentity(0, balanced) == 0);
    auto rebuild = balanced;
    rebuild.values.persistent_cache = PersistentCacheMode::Rebuild;
    assert(CurrentCpuCacheIdentity(123, rebuild) == CurrentCpuCacheIdentity(123, balanced));
    write("preset=3\njit_block_size=invalid\n");
    const auto malformed = ReadCurrentCpuProfile("profile");
    assert(!malformed.loaded && !malformed.error.empty());
    assert(malformed.values.preset == Preset::Balanced);
    assert(malformed.values.fast_memory == FastMemoryMode::Safe);
    assert(HashProfile(Get()) == HashProfile(baseline));
}
''')

    def test_profile_is_current_only_before_launch_and_cache_reset_does_not_rehash(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        setter = execution.block(source, 'extern "C" int executor_lsx4_ps5_runtime_set_guest_cpu_backend(')
        lock = execution.block(setter, 'if (g_guest_cpu_backend_selection_locked.load(')
        self.assertNotIn('ReadCurrentCpuProfile', lock)
        self.assertLess(setter.index('return static_cast<int>(effective);'),
                        setter.index('ReadCurrentCpuProfile'))
        current = execution.block(setter, 'if (requested == Ps5GuestCpuBackend::Current)')
        self.assertIn('ReadCurrentCpuProfile', current)
        self.assertIn('Executor::CpuTuning::ProfileMutex()', current)
        self.assertIn('ConfigureHostFeatureDisableMask', current)
        schedule = execution.block(current, 'if (g_ps5_current_cpu_profile.loaded)')
        self.assertIn('Common::ConfigureAndroidThreadScheduler(', schedule)
        self.assertIn('cpu_profile.scheduler', schedule)
        self.assertIn('cpu_profile.preferred_heavy_threads', schedule)
        self.assertNotIn('ConfigureAndroidThreadScheduler', lock)
        self.assertEqual(setter.count('Common::ConfigureAndroidThreadScheduler'), 2)
        fex = setter[setter.index('const auto fex_cpu_profile ='):]
        self.assertLess(fex.index('if (!fex_cpu_profile.loaded)'),
                        fex.index('Common::ConfigureAndroidThreadScheduler'))
        self.assertLess(fex.index('Common::ConfigureAndroidThreadScheduler'),
                        fex.index('Executor::Fex::Preflight(preflight)'))
        self.assertIn('static_cast<std::uint32_t>(fex_cpu_profile.values.scheduler)', fex)
        self.assertIn('fex_cpu_profile.values.preferred_heavy_threads', fex)
        self.assertEqual(current.count('ReadCurrentCpuProfile'), 1)
        self.assertEqual(setter.count('ReadCurrentCpuProfile'), 2)
        self.assertIn('preflight.cpu_tuning = Lsx4::Ps5Desktop::Ps5FexCpuTuning(fex_cpu_profile.values);', setter)
        self.assertIn('if (!fex_cpu_profile.loaded)', setter)
        configure = execution.block(source, 'void ConfigurePs5TranslationSessionForExecutable(')
        self.assertIn('CurrentCpuCacheIdentity', configure)
        self.assertNotIn('CurrentCpuCacheIdentity', execution.block(source, 'void ResetPs5TranslationSession('))
        self.assertNotIn('current_cpu_profile.h', (ROOT / 'src/executor/native_runtime_api.cpp').read_text())

    def test_scheduler_profile_preserves_explicit_os_and_performance(self):
        header = (ROOT / 'src/executor/ps5_desktop/current_cpu_profile.h').as_posix()
        self.execute('#include "'+header+'"\n#include <cassert>\n'+r'''
using namespace Lsx4::Ps5Desktop;
int main(){
 std::filesystem::create_directories("profile/runtime-config");
 for(unsigned mode=0;mode<4;++mode){
  {std::ofstream f("profile/runtime-config/android-cpu-tuning-v1.ini");
   f << "preset=4\nscheduler=" << mode << "\npreferred_heavy_threads=2\n";}
  const auto p=ReadCurrentCpuProfile("profile");
  assert(p.loaded && unsigned(p.values.scheduler)==mode && p.values.preferred_heavy_threads==2);
 }
}
''')


if __name__ == '__main__':
    unittest.main()
