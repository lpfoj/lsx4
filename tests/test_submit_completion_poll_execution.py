"""Execute the bounded post-submit policy without inventing GPU completion."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
VK = ROOT / 'funnel-arm/src/video_core/renderer_vulkan'


class SubmitCompletionPollTests(unittest.TestCase):
    def test_production_policy_bounds_defaults_and_real_completion(self):
        source = r'''
#include "video_core/renderer_vulkan/submit_completion_poll.h"
#include <cassert>
#include <cstdint>
using Vulkan::SubmitCompletionPoll;
int main() {
    for (unsigned mode = 0; mode < 4; ++mode) {
        SubmitCompletionPoll policy;
        for (unsigned i = 0; i < 64; ++i) {
            const bool enabled = mode != 0;
            const bool timeline = mode != 1;
            const bool serialized = mode == 2;
            const bool expected = mode != 3 || ((i + 1) % 8 == 0);
            assert(policy.ShouldRefresh(enabled, timeline, serialized) == expected);
        }
        assert(policy.Refreshes() == (mode == 3 ? 8 : 64));
        assert(policy.Cached() == (mode == 3 ? 56 : 0));
    }
    SubmitCompletionPoll policy;
    std::uint64_t confirmed = 0, driver_completed = 0;
    unsigned retired = 0;
    for (unsigned submit = 1; submit <= 24; ++submit) {
        driver_completed = submit > 5 ? submit - 5 : 0;
        if (policy.ShouldRefresh(true, true, false)) confirmed = driver_completed;
        // Callbacks see only driver-proven completion, never submitted ticks.
        if (confirmed >= 9 && retired == 0) ++retired;
        assert(confirmed <= driver_completed);
        if (submit < 16) assert(retired == 0);
    }
    assert(retired == 1 && confirmed == 19);
    // A real CPU consumer remains allowed to query even in a partial batch.
    driver_completed = 24;
    confirmed = driver_completed;
    assert(confirmed == 24);
    // Control/legacy/serialization boundaries reset the periodic budget.
    for (unsigned i = 0; i < 7; ++i) assert(!policy.ShouldRefresh(true, true, false));
    assert(policy.ShouldRefresh(false, true, false));
    for (unsigned i = 0; i < 7; ++i) assert(!policy.ShouldRefresh(true, true, false));
    assert(policy.ShouldRefresh(true, true, false));
    SubmitCompletionPoll other_scheduler;
    assert(!other_scheduler.ShouldRefresh(true, true, false));
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-submit-completion-') as directory:
            cpp, exe = Path(directory) / 'test.cpp', Path(directory) / 'test.exe'
            cpp.write_text(source)
            include = str(ROOT / 'funnel-arm/src')
            args = ([*compiler, '/I' + include, str(cpp), '/Fe:' + str(exe)] if msvc
                    else [*compiler, '-I' + include, str(cpp), '-o', str(exe)])
            compiled = subprocess.run(args, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(compiled.returncode, 0, compiled.stdout + compiled.stderr)
            subprocess.run([str(exe)], check=True)

    def test_opt_in_is_title_scoped_and_not_latched_before_identity(self):
        source = (VK / 'vk_scheduler.cpp').read_text()
        gate = source.split('bool ExecutorCachedSubmitCompletionEnabled()', 1)[1].split(
            'bool ExecutorSubmitCompletionStatsEnabled()', 1)[0]
        self.assertLess(gate.index('g_game_serial.empty()'), gate.index('static const bool'))
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled(', gate)
        self.assertIn('run-enable-cached-submit-completion-ab', gate)
        self.assertNotIn('getenv', gate)
        self.assertIn('#if !defined(LSX4_PS5_DESKTOP_PATH)', source[:source.index(gate)])

    def test_submit_keeps_real_success_publication_serial_wait_and_error_checks(self):
        source = (VK / 'vk_scheduler.cpp').read_text()
        body = source.split('bool Scheduler::QueueSubmitLocked(', 1)[1].split(
            'bool Scheduler::SubmitPendingBatchLocked(', 1)[0]
        failed = body.index('if (final_submit_result != vk::Result::eSuccess)')
        publish = body.index('PublishRetirementTick(final_tick)')
        poll = body.index('submit_completion_poll.ShouldRefresh(')
        self.assertLess(failed, publish)
        self.assertIn('return false;', body[failed:publish])
        self.assertLess(publish, poll)
        self.assertIn('master_semaphore.Wait(final_tick)', body[publish:poll])
        self.assertIn('master_semaphore.UsesTimelineSemaphore()', body[poll:])
        self.assertIn('master_semaphore.Refresh()', body[poll:])
        self.assertIn('master_semaphore.IsDeviceLost()', body[poll:])
        self.assertNotIn('gpu_tick.store', body)
        self.assertIn('master_semaphore.Refresh();', source.split(
            'void Scheduler::RetirementPendingOpsThread(', 1)[1])


if __name__ == '__main__':
    unittest.main()
