"""Execute production publication/drain code; foreign threads must not walk programs."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_pm4_host_completion_order_execution import extract
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_pipeline_cache.cpp'


class SrtInvalidationOwner(unittest.TestCase):
    def test_publication_drain_coalescing_and_racing_request(self):
        source = SOURCE.read_text()
        functions = '\n'.join(extract(source, 'void PipelineCache::' + name + '(')
                              for name in ('InvalidateSrtSnapshots',
                                           'DrainSrtSnapshotInvalidation',
                                           'ClearSrtSnapshotsOnGpuThread'))
        code = r'''
#define __ANDROID__ 1
#include <array>
#include <atomic>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <thread>
#include <vector>
#define CHECK(x) do{if(!(x))throw std::runtime_error(#x);}while(0)
std::function<void()> on_destroy;
struct Snapshot { ~Snapshot(){if(on_destroy){auto f=std::move(on_destroy);on_destroy={};f();}} };
struct Program {
 std::array<std::unique_ptr<Snapshot>,2> specialization_snapshots;
 size_t specialization_snapshot_count=2,srt_victim_snapshot_count=1;
};
struct PipelineCache {
 std::atomic<bool> srt_snapshot_invalidation_pending{false};
 std::mutex background_warmup_mutex;
 size_t background_warmup_generation=0;
 std::map<int,std::unique_ptr<Program>> program_cache;
 std::vector<int> srt_snapshot_victims{1},srt_snapshot_victim_clock{1};
 size_t srt_snapshot_object_count=3,srt_snapshot_retained_bytes=123;
 bool last_graphics_lookup_resolved=true;
 std::array<int,3> stage_bind_records{1,2,3};
 void InvalidateSrtSnapshots();
 void DrainSrtSnapshotInvalidation();
 void ClearSrtSnapshotsOnGpuThread();
};
''' + functions + r'''
int main(){
 PipelineCache c;
 c.program_cache[1]=std::make_unique<Program>();
 auto& p=*c.program_cache[1];
 for(auto& s:p.specialization_snapshots)s=std::make_unique<Snapshot>();
 c.program_cache[2]=nullptr; // a partially populated cache entry is safe.
 auto* retained=p.specialization_snapshots[0].get();
 c.DrainSrtSnapshotInvalidation();
 CHECK(c.background_warmup_generation==0 && c.last_graphics_lookup_resolved);
 // A foreign mapping thread must not acquire the cache mutex or touch objects.
 { std::unique_lock held(c.background_warmup_mutex);
   std::thread publisher([&]{for(int i=0;i<10000;++i)c.InvalidateSrtSnapshots();});
   publisher.join();
 }
 CHECK(p.specialization_snapshots[0].get()==retained);
 CHECK(c.srt_snapshot_object_count==3 && c.background_warmup_generation==0);
 // Reclaiming the old generation must not consume a newer request.
 on_destroy=[&]{std::thread publisher([&]{c.InvalidateSrtSnapshots();});publisher.join();};
 c.DrainSrtSnapshotInvalidation();
 CHECK(c.background_warmup_generation==1);
 CHECK(c.srt_snapshot_invalidation_pending.load());
 CHECK(!p.specialization_snapshots[0] && !p.specialization_snapshots[1]);
 CHECK(p.specialization_snapshot_count==0 && p.srt_victim_snapshot_count==0);
 CHECK(c.srt_snapshot_victims.empty() && c.srt_snapshot_victim_clock.empty());
 CHECK(c.srt_snapshot_object_count==0 && c.srt_snapshot_retained_bytes==0);
 CHECK(!c.last_graphics_lookup_resolved && c.stage_bind_records==std::array<int,3>{});
 c.DrainSrtSnapshotInvalidation();
 CHECK(c.background_warmup_generation==2 && !c.srt_snapshot_invalidation_pending.load());
 c.DrainSrtSnapshotInvalidation();
 CHECK(c.background_warmup_generation==2);
}
'''.replace('CHECK(!c.last_graphics_lookup_resolved && c.stage_bind_records==std::array<int,3>{});',
            'CHECK((!c.last_graphics_lookup_resolved && c.stage_bind_records==std::array<int,3>{}));')
        with tempfile.TemporaryDirectory(prefix='lsx4-srt-owner-') as tmp:
            path = Path(tmp)
            src, exe = path/'test.cpp', path/('test.exe' if os.name == 'nt' else 'test')
            src.write_text(code)
            cmd, env, msvc = compiler_command()
            args = ([str(src), '/Fe:'+str(exe), '/Fo:'+str(path/'test.obj')] if msvc
                    else [str(src), '-pthread', '-o', str(exe)])
            result = subprocess.run(cmd+args, cwd=path, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
            result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stdout+result.stderr)

    def test_gpu_boundaries_and_ps5_previous_path(self):
        source = SOURCE.read_text()
        publish = extract(source, 'void PipelineCache::InvalidateSrtSnapshots(')
        ps4 = publish.split('#else')[0]
        self.assertIn('defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)', ps4)
        self.assertNotIn('program_cache', ps4.split('srt_snapshot_invalidation_pending')[1])
        self.assertNotIn('scoped_lock', ps4)
        self.assertIn('ClearSrtSnapshotsOnGpuThread();', publish.split('#else')[1])
        for name in ('GetGraphicsPipeline', 'GetComputePipeline'):
            body = extract(source, 'PipelineCache::'+name+'(')
            self.assertLess(body.index('DrainSrtSnapshotInvalidation();'),
                            body.index('EnsureAsyncPipelineMode();'))
            self.assertIn('!defined(LSX4_PS5_DESKTOP_PATH)', body)
        raster = (SOURCE.parent/'vk_rasterizer.cpp').read_text()
        unmap = extract(raster, 'void Rasterizer::UnmapMemory(')
        self.assertLess(unmap.index('InvalidateShaderIdentityRange(addr, size)'),
                        unmap.index('InvalidateSrtSnapshots()'))


if __name__ == '__main__':
    unittest.main()
