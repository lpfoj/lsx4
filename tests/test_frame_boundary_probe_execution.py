"""Execute bounded diagnostic policy and the production no-readback boundary path."""
from pathlib import Path
import unittest
from tests.test_exact_snapshot_retry_execution import ExactSnapshotRetry, block

ROOT = Path(__file__).resolve().parents[1]
POLICY = ROOT / 'funnel-arm/src/video_core/texture_cache/gpu_content_probe_policy.h'
TEXTURE = ROOT / 'funnel-arm/src/video_core/texture_cache/texture_cache.cpp'
RASTER = ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_rasterizer.cpp'


class FrameBoundaryProbeExecution(unittest.TestCase):
    execute = ExactSnapshotRetry.execute

    def test_strict_modes_and_nonrenewable_one_boundary_budget(self):
        self.execute(r'''
#include <cassert>
#include <string>
#include "HEADER"
int main() {
 using namespace VideoCore;
 using M = FrameProbeBoundaryMode;
 assert(ParseFrameProbeBoundaryMode("baseline\n") == M::Baseline);
 assert(ParseFrameProbeBoundaryMode("render-end\r\n") == M::RenderEnd);
 assert(ParseFrameProbeBoundaryMode("submit-only\n") == M::SubmitOnly);
 assert(ParseFrameProbeBoundaryMode("complete") == M::Complete);
 for (auto invalid : {"", " ", "render-end wait", "wait", "submit", "baseline ", " baseline"})
  assert(ParseFrameProbeBoundaryMode(invalid) == M::Invalid);
 assert(ParseFrameProbeBoundaryMode(std::string(33, 'x')) == M::Invalid);
 assert(ParseFrameProbeBoundaryMode(std::string_view{"baseline\0", 9}) == M::Invalid);
 FrameProbeBoundaryBudget b;
 assert(!b.Claim(0, M::RenderEnd));
 assert(!b.Claim(1, M::Invalid));
 for (unsigned epoch=1; epoch<=8; ++epoch) {
  assert(b.Claim(epoch, epoch%2 ? M::Baseline : M::RenderEnd));
  assert(!b.Claim(epoch, M::RenderEnd));
  assert(!b.Claim(epoch-1, M::RenderEnd));
 }
 for (unsigned epoch=9; epoch<10000; ++epoch) assert(!b.Claim(epoch, M::RenderEnd));
 assert(b.total_count==8 && b.epoch==8);
}
'''.replace('HEADER', POLICY.as_posix()))

    def test_production_boundary_separates_submit_completion_without_copies(self):
        function = block(TEXTURE.read_text(), 'bool TextureCache::ExecutorGpuTargetedBoundaryProbe(')
        self.execute(r'''
#define __ANDROID__ 1
#include <cassert>
#include <mutex>
#include "HEADER"
using u64=std::uint64_t;
bool active=true; u64 capture_epoch=1;
namespace AmdGpu::RenderWaveTrace {
 bool LateFrameCaptureActive(){return active;}
 u64 LateFrameCaptureEpoch(){return capture_epoch;}
 template<class... Args> void LateEvidence(const char*, Args...){}
}
namespace Vulkan { struct SubmitInfo {}; struct Scheduler {
 enum class EndRenderingReason {RasterizerBarrier};
 enum class ExecutorFinishReason {TextureProbe};
 unsigned ends=0,flushes=0,finishes=0; bool rendering=true;u64 tick=42;
 u64 CurrentTick()const{return tick;}
 bool IsRendering()const{return rendering;}
 void EndRendering(EndRenderingReason){++ends;rendering=false;}
 void Flush(SubmitInfo&){++flushes;++tick;rendering=false;}
 void Finish(ExecutorFinishReason){++finishes;++tick;rendering=false;}
};}
namespace VideoCore {
struct State {
 std::mutex mutex;
 bool boundary_requested=true,targeted_only=true;
 struct {unsigned count=1;}targeted;
 FrameProbeBoundaryMode boundary_mode=FrameProbeBoundaryMode::Baseline;
 FrameProbeBoundaryBudget boundary_budget;
} state;
State& ExecutorGpuLateProbeRuntime(){return state;}
void ExecutorGpuLateProbeResetLocked(State&,u64){} // reader tested separately
struct TextureCache {
 Vulkan::Scheduler scheduler;
 bool ExecutorGpuTargetedBoundaryProbe(u64,u64,u64,bool=false);
};
FUNCTION
}
int main() {
 using namespace VideoCore;
 using M=FrameProbeBoundaryMode;
 TextureCache c;
 active=false;assert(!c.ExecutorGpuTargetedBoundaryProbe(1,10,7));active=true;
 assert(!c.ExecutorGpuTargetedBoundaryProbe(2,10,7));
 state.boundary_requested=false;assert(!c.ExecutorGpuTargetedBoundaryProbe(1,10,7));
 state.boundary_requested=true;
 assert(c.ExecutorGpuTargetedBoundaryProbe(1,10,7));
 assert(c.scheduler.ends==0 && c.scheduler.rendering && state.boundary_budget.total_count==1);
 state.boundary_mode=M::RenderEnd;
 assert(c.ExecutorGpuTargetedBoundaryProbe(1,11,7)); // same epoch cannot rearm
 assert(c.scheduler.ends==0);
 capture_epoch=2;assert(c.ExecutorGpuTargetedBoundaryProbe(2,12,7));
 assert(c.scheduler.ends==1 && !c.scheduler.rendering && c.scheduler.CurrentTick()==42);
 state.boundary_mode=M::Invalid;capture_epoch=3;
 assert(c.ExecutorGpuTargetedBoundaryProbe(3,13,7)); // suppress readback fallback
 assert(c.scheduler.ends==1 && state.boundary_budget.total_count==2);
 state.boundary_mode=M::RenderEnd;state.targeted.count=2;
 assert(c.ExecutorGpuTargetedBoundaryProbe(3,14,7));assert(c.scheduler.ends==1);
 state.targeted.count=1;state.targeted_only=false;
 assert(c.ExecutorGpuTargetedBoundaryProbe(3,15,7));assert(c.scheduler.ends==1);
 state.targeted_only=true;
 state.boundary_mode=M::SubmitOnly;
 assert(c.ExecutorGpuTargetedBoundaryProbe(3,16,7)); // unsafe late point fails closed
 assert(c.scheduler.flushes==0 && state.boundary_budget.total_count==2);
 assert(c.ExecutorGpuTargetedBoundaryProbe(3,16,7,true));
 assert(c.scheduler.flushes==1 && c.scheduler.finishes==0 && c.scheduler.CurrentTick()==43);
 capture_epoch=4;state.boundary_mode=M::Complete;
 assert(c.ExecutorGpuTargetedBoundaryProbe(4,17,7)); // no completion on prepared handles
 assert(c.scheduler.finishes==0 && state.boundary_budget.total_count==3);
 assert(c.ExecutorGpuTargetedBoundaryProbe(4,17,7,true));
 assert(c.scheduler.finishes==1 && c.scheduler.CurrentTick()==44);
 state.boundary_mode=M::RenderEnd;
 for(capture_epoch=5;capture_epoch<=8;++capture_epoch)
  assert(c.ExecutorGpuTargetedBoundaryProbe(capture_epoch,16,7));
 assert(c.scheduler.ends==5 && state.boundary_budget.total_count==8);
 for(auto mode:{M::Baseline,M::RenderEnd,M::SubmitOnly,M::Complete}) {
  state.boundary_mode=mode;capture_epoch=9;
  assert(c.ExecutorGpuTargetedBoundaryProbe(9,17,7,true));
 }
 assert(c.scheduler.ends==5 && c.scheduler.flushes==1 && c.scheduler.finishes==1);
}
'''.replace('HEADER', POLICY.as_posix()).replace('FUNCTION', function))
        for forbidden in ('scheduler.Wait(',
                          'copyImage', 'copyBuffer', 'ResetBindings(', 'drawIndexed('):
            self.assertNotIn(forbidden, function)
        self.assertIn('(!advances_tick || before_resources)', function)
        self.assertNotIn('scheduler.Flush();', function)
        self.assertIn('Vulkan::SubmitInfo submit_info{};', function)
        self.assertEqual(function.count('scheduler.Flush(submit_info);'), 1)
        self.assertEqual(function.count('scheduler.Finish('), 1)

    def test_tick_changing_control_precedes_all_next_draw_resources(self):
        raster = RASTER.read_text()
        for signature in ('void Rasterizer::Draw(', 'void Rasterizer::DrawIndirect('):
            draw = block(raster, signature)
            control = draw.index('texture_cache.ExecutorGpuTargetedBoundaryProbe(')
            for preparation in ('pipeline_cache.GetGraphicsPipeline(', 'PrepareRenderState(',
                                'BeginReadOnlyDescriptorSnapshotBatch(', 'BindResources(',
                                'PrepareVertexBuffers(', 'PrepareIndexBuffer('):
                self.assertLess(control, draw.index(preparation))
            safe_call = draw[control:draw.index('#endif', control)]
            self.assertIn('pending.fragment_hash, true)', safe_call)
            self.assertIn('executor_gpu_late_pass_probe = {};', safe_call)
            self.assertIn('executor_gpu_late_pass_probe.epoch = pending.epoch;', safe_call)
        late = block(raster, 'void Rasterizer::ExecutorGpuLatePassFlush(')
        self.assertNotIn('completed.fragment_hash, true', late)

    def test_ps5_boundary_is_a_noop_without_scheduler_access(self):
        function = block(TEXTURE.read_text(), 'bool TextureCache::ExecutorGpuTargetedBoundaryProbe(')
        self.execute(r'''
#define __ANDROID__ 1
#define LSX4_PS5_DESKTOP_PATH 1
#include <cassert>
#include <cstdint>
using u64=std::uint64_t;
namespace VideoCore {
struct TextureCache { bool ExecutorGpuTargetedBoundaryProbe(u64,u64,u64,bool); };
FUNCTION
}
int main(){
 VideoCore::TextureCache c;
 assert(!c.ExecutorGpuTargetedBoundaryProbe(1,2,3,false));
 assert(!c.ExecutorGpuTargetedBoundaryProbe(1,2,3,true));
}
'''.replace('FUNCTION', function))
        raster = RASTER.read_text()
        for comment in ('// Explicit control for the PREVIOUS selected draw',
                        '// Same safe observer boundary as Draw'):
            self.assertIn('#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)\n    ' + comment, raster)

    def test_scoped_single_selection_and_all_intermediate_readbacks_suppressed(self):
        texture = TEXTURE.read_text()
        reset = block(texture, 'void ExecutorGpuLateProbeResetLocked(')
        scoped = reset.split('#if !defined(LSX4_PS5_DESKTOP_PATH)', 1)[1].split('#endif', 1)[0]
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled(\n        "run-diagnostic-frame-boundary")', scoped)
        self.assertIn('state.targeted_only && state.targeted.count == 1', scoped)
        self.assertIn('std::array<char, 33>', scoped)
        self.assertIn('ParseFrameProbeBoundaryMode(', scoped)
        self.assertNotIn('boundary_budget =', reset)
        probe = block(texture, 'void TextureCache::ExecutorGpuContentProbe(')
        self.assertLess(probe.index('late_capture && ExecutorGpuBoundaryProbeRequested()'),
                        probe.index('download_buffer.Map('))
        raster = RASTER.read_text()
        flush = block(raster, 'void Rasterizer::ExecutorGpuLatePassFlush(')
        self.assertLess(flush.index('ExecutorGpuTargetedBoundaryProbe('),
                        flush.index('texture_cache.ExecutorGpuContentProbe('))
        self.assertIn('executor_gpu_probe_selected && !texture_cache.ExecutorGpuBoundaryProbeRequested()', raster)
        self.assertIn('!texture_cache.ExecutorGpuBoundaryProbeRequested() &&\n        geometry_evidence_programs.Claim', raster)
        presets = (ROOT/'funnel-arm/src/common/title_scoped_optimization_marker.h').read_text()
        self.assertNotIn('run-diagnostic-frame-boundary', presets)


if __name__ == '__main__':
    unittest.main()
