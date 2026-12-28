"""Execute the production idle boundary without permitting synthetic completion."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'funnel-arm/src/video_core/amdgpu/liverpool.cpp'


def body(source, signature):
    start = source.index(signature)
    pos = source.index('{', start) + 1
    depth = 1
    while depth:
        depth += (source[pos] == '{') - (source[pos] == '}')
        pos += 1
    return source[start:pos]


class IdleCompletion(unittest.TestCase):
    def test_production_boundary_and_retired_only_publication(self):
        function = body(SOURCE.read_text(), 'void Liverpool::PublishGpuCompletionBeforeIdleForExecutor()')
        code = r'''
#include <atomic>
#include <stdexcept>
#include <iostream>
#include <vector>
using u64 = unsigned long long;
void check(bool b) { if (!b) throw std::runtime_error("idle boundary contract"); }
bool ExecutorEopTraceEnabled() { return true; }
#define ANDROID_LOG_INFO 0
template<class... T> void __android_log_print(T...) {}
struct Scheduler {u64 CurrentTick() const {return 7;}};
struct Rasterizer {Scheduler s; Scheduler& GetScheduler(){return s;}};
struct Liverpool {
 Rasterizer r; Rasterizer* rasterizer = &r;
 bool terminal = false, executor_completion_flush_pending = true;
 std::atomic<unsigned> num_commands{0}, num_submits{0};
 std::atomic<bool> submit_done{false};
 int submits = 0, label = -1; bool queued = false;
 std::vector<int> executor_completion_batch, executor_typed_completion_batch;
 int publications = 0;
 bool IsRendererTerminal() const {return terminal;}
 void PublishGpuCompletionBatchForExecutor() {
  if (executor_completion_batch.empty() && executor_typed_completion_batch.empty()) return;
  ++publications; queued = true;
  executor_completion_batch.clear(); executor_typed_completion_batch.clear();
 }
 void FlushGpuCompletionBatchForExecutor(bool force, bool sync) {
  check(!force && !sync);
  if (!executor_completion_flush_pending) return;
  PublishGpuCompletionBatchForExecutor(); ++submits; queued = true;
  executor_completion_flush_pending = false;
 }
 void retire() {check(queued); label = 83; queued = false;}
 void PublishGpuCompletionBeforeIdleForExecutor();
};
''' + function + r'''
int main() {
 Liverpool p;
 p.PublishGpuCompletionBeforeIdleForExecutor();
 check(p.submits == 1 && p.label == -1 && p.queued);
 p.PublishGpuCompletionBeforeIdleForExecutor();check(p.submits == 1);
 p.retire();check(p.label == 83);
 // All runnable/terminal/empty routes preserve their previous batching.
 for (int c = 0; c < 6; ++c) {
  Liverpool q;
  if(c == 0) q.num_commands = 1;
  if(c == 1) q.num_submits = 1;
  if(c == 2) q.submit_done = true;
  if(c == 3) q.executor_completion_flush_pending = false;
  if(c == 4) q.terminal = true;
  if(c == 5) q.rasterizer = nullptr;
  q.PublishGpuCompletionBeforeIdleForExecutor();
  check(q.submits == 0 && q.label == -1);
 }
 // Several ready submits coalesce, then make progress without a future producer.
 Liverpool q;q.num_submits = 3;
 for(int n=3;n>0;--n){q.PublishGpuCompletionBeforeIdleForExecutor();--q.num_submits;}
 check(q.submits == 0);q.PublishGpuCompletionBeforeIdleForExecutor();
 check(q.submits == 1 && q.label == -1);q.retire();check(q.label == 83);
 // A label-only packet targets an earlier GPU tick: no new command buffer,
 // but the deferred callback still must reach the retirement scheduler.
 // This is the captured inFAMOUS state: idle, flush_pending=false, batch!=empty.
 for (bool typed : {false, true}) {
  Liverpool label_only; label_only.executor_completion_flush_pending = false;
  (typed ? label_only.executor_typed_completion_batch : label_only.executor_completion_batch).push_back(83);
  label_only.PublishGpuCompletionBeforeIdleForExecutor();
  check(label_only.publications == 1 && label_only.submits == 0);
  check(label_only.queued && label_only.label == -1);
  label_only.PublishGpuCompletionBeforeIdleForExecutor();
  check(label_only.publications == 1 && label_only.submits == 0);
  label_only.retire(); check(label_only.label == 83);
 }
 // New runnable work still owns batching, including label-only completions.
 for (int active = 0; active < 3; ++active) {
  Liverpool busy; busy.executor_completion_flush_pending = false;
  busy.executor_completion_batch.push_back(83);
  if (active == 0) busy.num_commands = 1;
  if (active == 1) busy.num_submits = 1;
  if (active == 2) busy.submit_done = true;
  busy.PublishGpuCompletionBeforeIdleForExecutor();
  check(busy.publications == 0 && busy.submits == 0 && busy.label == -1);
 }
 std::cout << "PASS idle flush, deferred retirement, batching, negative gates\n";
}
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-idle-completion-') as temp:
            directory = Path(temp)
            source = directory / 'test.cpp'
            binary = directory / ('test.exe' if os.name == 'nt' else 'test')
            source.write_text(code)
            command, env, msvc = compiler_command()
            command += ([str(source), '/Fe:' + str(binary), '/Fo:' + str(directory / 'test.obj')]
                        if msvc else [str(source), '-o', str(binary)])
            built = subprocess.run(command, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=15)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            print(run.stdout.strip())

    def test_boundary_precedes_consumer_sleep_without_host_wait(self):
        source = SOURCE.read_text()
        process = body(source, 'void Liverpool::Process(std::stop_token stoken)')
        self.assertLess(process.index('PublishGpuCompletionBeforeIdleForExecutor();'),
                        process.index('gpu_wake_event.Wait('))
        function = body(source, 'void Liverpool::PublishGpuCompletionBeforeIdleForExecutor()')
        for forbidden in ('->Finish(', '.Wait(', 'SignalFence(', 'WriteFence', 'Signal('):
            self.assertNotIn(forbidden, function)


if __name__ == '__main__':
    unittest.main()
