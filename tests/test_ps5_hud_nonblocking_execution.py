"""Exercise the production HUD admission while a loader holds the runtime lock."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class NonblockingHud(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_busy_loader_returns_without_reading_unlocked_counters(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        body = execution.block(source, 'extern "C" int executor_lsx4_ps5_runtime_hud_stats(')


        admission = body[:body.index('    const Lsx4FexBackendApiV3*')]
        self.execute(r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <chrono>
#include <cstdint>
#include <future>
#include <mutex>
#include <thread>
struct Runtime { std::mutex mutex; uint64_t agc_draw_count=27,agc_submit_count=9; } g_runtime;
namespace Lsx4::Translation { int ReadTranslationCounters(){return 0;} }
''' + admission + r'''
    values[0]=draw_count; values[1]=submit_count; return 99;
}
int main(){
 std::array<uint64_t,99> values; values.fill(88);
 assert(executor_lsx4_ps5_runtime_hud_stats(nullptr,99)==-1);
 assert(executor_lsx4_ps5_runtime_hud_stats(values.data(),98)==-1);
 assert(values[0]==88);
 std::unique_lock loader(g_runtime.mutex);
 auto sample=std::async(std::launch::async,[&]{
   return executor_lsx4_ps5_runtime_hud_stats(values.data(),values.size());
 });
 assert(sample.wait_for(std::chrono::milliseconds(150))==std::future_status::ready);
 assert(sample.get()==-2);
 for(auto v:values) assert(v==0); // unavailable, never unlocked/stale reads
 loader.unlock();
 assert(executor_lsx4_ps5_runtime_hud_stats(values.data(),values.size())==99);
 assert(values[0]==27&&values[1]==9);
 assert(g_runtime.mutex.try_lock()); // successful sampling also releases ownership
 g_runtime.mutex.unlock();
}
''')

    def test_unavailable_sample_keeps_android_previous_statistics(self):
        native = (ROOT / 'android-app/app/src/main/cpp/runtime_bridge.cpp').read_text()
        jni = execution.block(native, 'Java_app_lsx4_android_RuntimeBridge_runtimeHudStats(')
        self.assertIn('returned_count <= 0', jni)
        self.assertIn('return env->NewLongArray(0);', jni)
        java = (ROOT / 'android-app/app/src/main/java/app/lsx4/android/MainActivity.java').read_text()
        sample = execution.block(java, '    private void sampleRuntimeHudStats()')
        successful = execution.block(sample, 'if (stats != null && stats.length >= 11)')
        self.assertIn('runtimeHudCurrentStats = stats;', successful)
        self.assertIn('loadingState.sample(null);', sample)
        self.assertEqual(sample.count('runtimeHudCurrentStats ='), 1)


if __name__ == '__main__':
    unittest.main()
