"""Execute bounded GPU polling policy without a device or Vulkan mock completion."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / 'funnel-arm/src/video_core/buffer_cache/bounded_completion_poll.h'


class MappedReadbackPolling(unittest.TestCase):
    def test_completion_timeout_terminal_and_query_bound(self):
        code = r'''
#include <cassert>
#include <chrono>
#include "HEADER"
using namespace std::chrono;
struct Probe {
    int us = 0, queries = 0, pauses = 0, completion_at = 99999, terminal_at = 99999;
    int query_cost = 0;
    bool done = false, lost = false;
    bool Run() {
        return VideoCore::PollCompletionBounded(
            [&] { return done; }, [&] { return lost; },
            [&] { ++queries; us += query_cost; done = us >= completion_at;
                  lost = us >= terminal_at; },
            [&] { ++pauses; ++us; lost = us >= terminal_at; },
            [&] { return steady_clock::time_point{} + microseconds{us}; },
            microseconds{8000}, microseconds{25});
    }
};
int main() {
    { Probe p; p.done = true; assert(p.Run()); assert(p.queries == 0 && p.pauses == 0); }
    { Probe p; p.lost = true; p.done = true; assert(!p.Run()); assert(p.queries == 0); }
    { Probe p; p.completion_at = 60; assert(p.Run());
      assert(p.us == 75 && p.queries == 4); }
    { Probe p; assert(!p.Run()); assert(p.us == 8000 && p.queries == 320); }
    { Probe p; p.terminal_at = 60; assert(!p.Run());
      assert(p.us == 60 && p.queries == 3); }
    { Probe p; p.query_cost = 70; p.completion_at = 150; assert(p.Run());
      assert(p.queries == 2 && p.us == 165); }
    { Probe p; p.query_cost = 70; p.terminal_at = 60; p.completion_at = 60;
      assert(!p.Run()); assert(p.queries == 1); }
    { Probe p; p.completion_at = 8001; assert(!p.Run()); assert(!p.done); }
}
'''.replace('HEADER', HEADER.as_posix())
        with tempfile.TemporaryDirectory(prefix='lsx4-mapped-poll-') as folder:
            d = Path(folder)
            src = d / 'probe.cpp'
            exe = d / ('probe.exe' if os.name == 'nt' else 'probe')
            src.write_text(code)
            cmd, env, msvc = compiler_command()
            args = ([str(src), '/Fe:' + str(exe), '/Fo:' + str(d / 'probe.obj')]
                    if msvc else [str(src), '-o', str(exe)])
            result = subprocess.run(cmd + args, cwd=d, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            subprocess.run([str(exe)], check=True, timeout=10)

    def test_scope_and_fallback_preserved(self):
        source = (HEADER.parent / 'buffer_cache.cpp').read_text()
        start = source.index('if (retired && writer_tick > known_tick)')
        body = source[start:source.index('++mapped_writer_waits;', start)]
        self.assertIn('scheduler.SubmitThrough(writer_tick);', body)
        self.assertIn('#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)', body)
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled(', body)
        self.assertIn('run-enable-mapped-readback-poll-backoff-ab', body)
        self.assertIn('semaphore->IsFree(writer_tick)', body)
        self.assertIn('semaphore->IsDeviceLost()', body)
        self.assertIn('retired = scheduler.IsFree(writer_tick);', body)
        self.assertNotIn('retired = true', body)


if __name__ == '__main__':
    unittest.main()
