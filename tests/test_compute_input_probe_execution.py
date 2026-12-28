"""Execute production observer selection/liveness and verify post-dispatch placement."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_exact_snapshot_retry_execution import block
from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]

class ComputeInputProbeTests(unittest.TestCase):
    def sources(self):
        return ((ROOT/'funnel-arm/src/video_core/texture_cache/texture_cache.cpp').read_text(),
                (ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_rasterizer.cpp').read_text())

    def execute(self, source):
        command, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-compute-probe-') as directory:
            cpp=Path(directory)/'test.cpp';exe=Path(directory)/'test.exe'
            cpp.write_text(source)
            args=[str(cpp),f'/Fe:{exe}'] if msvc else [str(cpp),'-o',str(exe)]
            build=subprocess.run(command+args,cwd=directory,env=env,capture_output=True,text=True,timeout=60)
            self.assertEqual(build.returncode,0,build.stdout+build.stderr)
            run=subprocess.run([str(exe)],capture_output=True,text=True,timeout=10)
            self.assertEqual(run.returncode,0,run.stdout+run.stderr)

    def test_actual_startup_selector_obeys_hash_and_bounds(self):
        text,_=self.sources()
        sequence=block(text,'bool ExecutorGpuProbeSequenceSelected(')
        selector=block(text,'bool TextureCache::ExecutorGpuContentProbeDispatchSelected(')
        body=selector[selector.index('{'):]
        config=block(text,'struct ExecutorGpuContentProbeConfig')+';'


        self.execute(r'''
#define __ANDROID__ 1
#include <cstdint>
#include <mutex>
#include <cstdio>
using u64=std::uint64_t; using u32=std::uint32_t;
namespace AmdGpu { struct RenderWaveTrace {
 static bool LateFrameCaptureActive(){return false;}
 static u64 LateFrameCaptureEpoch(){return 0;}
}; }
struct Runtime {std::mutex mutex;bool targeted_only{};u32 dispatch_count{};};
Runtime& ExecutorGpuLateProbeRuntime(){static Runtime r;return r;}
void ExecutorGpuLateProbeResetLocked(Runtime&,u64){}
''' + config + r'''
struct HarnessConfig : ExecutorGpuContentProbeConfig { u64 dispatch_hash{}; } config;
const auto& ExecutorGpuProbeConfig(){return config;}
''' + sequence + '\nbool selected(u64 sequence,u64 shader_hash) '+body+r'''
int main(){
 config.enabled=true;config.dispatch_first=10;config.dispatch_count=2;
 config.dispatch_hash=0x1234;
 if(selected(10,0xabcd)){std::fputs("wrong compute hash selected\n",stderr);return 1;}
 if(selected(9,0x1234)||!selected(10,0x1234)||!selected(11,0x1234)||selected(12,0x1234))return 2;
 config.dispatch_hash=0;
 if(!selected(10,0xabcd))return 3;
 config.enabled=false;
 if(selected(10,0x1234))return 4;
 config.enabled=true;config.dispatch_count=0;
 if(selected(10,0x1234))return 5;
}
''')

    def test_actual_probe_rejects_retired_and_recycled_slots_before_access(self):
        text,_=self.sources()
        probe=block(text,'void TextureCache::ExecutorGpuContentProbe(')
        prefix=probe[probe.index('{')+1:probe.index('    if (late_capture && ExecutorGpuBoundaryProbeRequested())')]
        prefix=prefix.replace('#if defined(__ANDROID__)','')
        self.execute(r'''
#include <cstdint>
#include <cstdio>
using u64=std::uint64_t;using u32=std::uint32_t;
struct Config {bool enabled=true;} config;
const Config& ExecutorGpuProbeConfig(){return config;}
namespace AmdGpu {struct RenderWaveTrace {static bool LateFrameCaptureActive(){return false;}};
 struct Pm4DiffTrace {static bool Active(){return false;}};}
struct Image {u64 image_uid=7;};
struct Slots {bool live=true;u32 reads=0,checks=0;Image image;
 bool is_allocated(u32 id){++checks;return id==1&&live;}
 Image& operator[](u32){++reads;return image;}
} slot_images;
bool observed=false;
void observe(u32 image_id,u64 expected_image_uid){
''' + prefix + r'''
 (void)slot_images[image_id];observed=true;
}
void reset(){slot_images=Slots{};observed=false;config.enabled=true;}
int main(){
 reset();slot_images.live=false;observe(1,7);
 if(observed||slot_images.reads){std::fputs("retired image accessed\n",stderr);return 1;}
 reset();observe(1,8);
 if(observed){std::fputs("recycled slot accepted\n",stderr);return 2;}
 reset();observe(1,7);if(!observed)return 3;
 reset();observe(1,0);if(!observed)return 4;
 reset();observe(0,0);if(observed||slot_images.reads)return 5;
 reset();config.enabled=false;observe(1,7);
 if(observed||slot_images.reads||slot_images.checks)return 6;
}
''')

    def test_inputs_are_explicit_default_off_and_hash_restricted(self):
        text,_=self.sources()
        config=block(text,'struct ExecutorGpuContentProbeConfig')+';'
        enabled=block(text,'bool TextureCache::ExecutorGpuContentProbeDispatchInputsEnabled(')
        body=enabled[enabled.index('{'):]
        self.execute(r'''
#define __ANDROID__ 1
#include <cstdint>
using u64=std::uint64_t;using u32=std::uint32_t;
''' + config + r'''
ExecutorGpuContentProbeConfig config;
const auto& ExecutorGpuProbeConfig(){return config;}
bool enabled() ''' + body + r'''
int main(){
 if(enabled())return 1;
 config.enabled=true;if(enabled())return 2;
 config.dispatch_inputs=true;if(!enabled())return 3;
 config.enabled=false;if(enabled())return 4;
}
''')
        api=(ROOT/'src/executor/native_runtime_api.cpp').read_text()
        self.assertIn('ProbeConfigKey{"dispatchInputs", "EXECUTOR_GPU_CONTENT_PROBE_DISPATCH_INPUTS", 0, 1}',api)
        self.assertIn('ProbeConfigKey{"dispatchHash", "EXECUTOR_GPU_CONTENT_PROBE_DISPATCH_HASH", 0,',api)
        self.assertIn('ExecutorGpuProbeEnvU64("EXECUTOR_GPU_CONTENT_PROBE_DISPATCH_INPUTS", 0)',text)

    def test_both_dispatch_paths_observe_after_recording_and_keep_uid(self):
        _,raster=self.sources()
        for signature,dispatch in (('void Rasterizer::DispatchDirect(', 'cmdbuf.dispatch('),
                                   ('void Rasterizer::DispatchIndirect(', 'cmdbuf.dispatchIndirect(')):
            body=block(raster,signature)
            observer=body.index('if (texture_cache.ExecutorGpuContentProbeDispatchInputsEnabled())')
            self.assertLess(body.index(dispatch),observer)
            self.assertLess(observer,body.rindex('ResetBindings();'))
            self.assertNotIn('cmdbuf.',body[observer:])
            self.assertIn('ExecutorGpuContentProbeDispatchSelected(executor_gpu_probe_dispatch, cs.pgm_hash)',body)
            self.assertIn('SampledAfterDispatch',body)
            self.assertIn('storageAlias=%u',body)
            self.assertEqual(body.count('executor_gpu_probe_dispatch, probe.image_uid);'),2)
        binding=block(raster,'void Rasterizer::BindTextures(')
        self.assertIn('static_cast<VkImageView>(*image_view->image_view)),\n                        image.image_uid,',binding)

if __name__=='__main__':unittest.main()
