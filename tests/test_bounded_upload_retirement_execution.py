"""Execute the production lifetime branch with a deterministic GPU timeline."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
VK = ROOT / 'funnel-arm/src/video_core/renderer_vulkan'

class BoundedUploadRetirement(unittest.TestCase):
    def test_production_lifetime_and_default_route(self):
        text = (ROOT / 'funnel-arm/src/video_core/buffer_cache/buffer_cache.cpp').read_text(encoding='utf-8')
        start = text.rfind('        if (transient_upload_buffer) {', 0, text.index('const u64 synchronous_threshold'))
        branch = text[start:text.index('        TouchBuffer(buffer);', start)]
        source = r'''
#include <cassert>
#include <memory>
#include <functional>
#include <cstdint>
using u64 = uint64_t;
struct Policy {u64 synchronous_upload_threshold;};
struct Instance {
  struct Profile {Policy memory_policy;} profile;
  const Profile& GetCapabilityProfile() const {return profile;}
};
namespace Vulkan {struct Scheduler {enum class ExecutorFinishReason {BufferCacheRetirement};};}
struct Timeline {
  bool completed=false; int finishes=0, pops=0;
  std::function<void()> pending;
  template<class F> void DeferOperation(F fn) {
    assert(!pending);
    auto owner=std::make_shared<F>(std::move(fn));
    pending=[owner]{(*owner)();};
  }
  void Finish(Vulkan::Scheduler::ExecutorFinishReason) {completed=true; ++finishes;}
  void PopPendingOperations(bool wait) {
    assert(wait && completed); ++pops;
    if(pending) {pending(); pending={};}
  }
};
struct Buffer {
  Timeline& scheduler; bool& destroyed;
  Buffer(Timeline& s,bool& d):scheduler(s),destroyed(d) {}
  ~Buffer() {assert(scheduler.completed); destroyed=true;}
};
void run(u64 threshold,u64 capacity,bool expect_sync,bool has_upload=true) {
  Instance instance{{{threshold}}}; Timeline scheduler;
  bool destroyed=false;
  std::unique_ptr<Buffer> transient_upload_buffer;
  if(has_upload) transient_upload_buffer=std::make_unique<Buffer>(scheduler,destroyed);
  const u64 reserved_upload_capacity=capacity;
''' + branch + r'''
  assert(!transient_upload_buffer);
  assert(scheduler.finishes==(expect_sync?1:0));
  assert(scheduler.pops==(expect_sync?1:0));
  assert(destroyed==expect_sync);
  if(has_upload && !expect_sync) {
    scheduler.Finish(Vulkan::Scheduler::ExecutorFinishReason::BufferCacheRetirement);
    scheduler.PopPendingOperations(true);
    assert(destroyed);
  }
}
int main() {
  run(0,2063958016ULL,false);
  run(256,255,false); run(256,256,true); run(256,2063958016ULL,true);
  run(256,2063958016ULL,false,false);
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-upload-retirement-') as directory:
            cpp, exe = Path(directory)/'test.cpp', Path(directory)/'test.exe'
            cpp.write_text(source)
            args = [str(cpp),f'/Fe:{exe}'] if msvc else [str(cpp),'-o',str(exe)]
            result = subprocess.run(compiler+args,cwd=directory,env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            subprocess.run([str(exe)],check=True,capture_output=True,text=True)

    def test_policy_default_off_and_title_scoped_ps4_only(self):
        policy = (VK/'vk_capability_profile.h').read_text(encoding='utf-8')
        self.assertIn('u64 synchronous_upload_threshold{};',policy)
        function = policy.split('constexpr MemoryPolicy ApplyBoundedUploadDiagnostic',1)[1].split('\n}',1)[0]
        self.assertIn('if (requested)',function)
        self.assertEqual(function.count('policy.'),1)
        instance = (VK/'vk_instance.cpp').read_text(encoding='utf-8')
        start = instance.index('capability_profile.memory_policy = ApplyBoundedUploadDiagnostic')
        before = instance[:start]
        self.assertGreater(before.rfind('#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)'),before.rfind('#endif'))
        body = instance[start:instance.index('#endif',start)]
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled("run-diagnostic-bounded-upload")',body)
        self.assertNotIn('CUSA',body)

if __name__ == '__main__':
    unittest.main()
