from pathlib import Path
import unittest
from tests.test_exact_snapshot_retry_execution import ExactSnapshotRetry

ROOT = Path(__file__).resolve().parents[1]


class BoundedFrameEvidence(unittest.TestCase):
    execute = ExactSnapshotRetry.execute

    def test_selected_checkpoint_splits_only_explicit_observer_before_bind(self):
        raster = (ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_rasterizer.cpp').read_text()
        transition = raster.split('void Rasterizer::ExecutorGpuLatePassTransition(', 1)[1].split('void Rasterizer::ExecutorGpuLatePassArm(', 1)[0]
        self.assertLess(transition.index('if (!AmdGpu::RenderWaveTrace::LateFrameCaptureActive())'),
                        transition.index('const bool targeted_boundary'))
        self.assertIn('executor_gpu_late_pass_probe.armed &&\n        texture_cache.ExecutorGpuTargetedFrameProbeActive()', transition)
        self.assertNotIn('selected_boundary', transition)
        self.assertIn('executor_gpu_late_pass_probe.armed &&', transition)
        self.assertIn('targeted_boundary ? "targeted_draw_end" : reason', transition)
        texture = (ROOT/'funnel-arm/src/video_core/texture_cache/texture_cache.cpp').read_text()
        active = texture.split('bool TextureCache::ExecutorGpuTargetedFrameProbeActive()', 1)[1].split('bool TextureCache::ExecutorGpuContentProbeDrawSelected(', 1)[0]
        self.assertIn('#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)', active)
        self.assertIn('LateFrameCaptureActive()', active)
        self.assertIn('runtime.targeted_only && runtime.targeted.count != 0', active)
        self.assertEqual(raster.count('executor_gpu_probe_draw, "graphics_signature");'), 2)
        for part in raster.split('executor_gpu_probe_draw, "graphics_signature");')[1:]:
            self.assertLess(part.index('pipeline->BindResources('), part.index('ExecutorGpuLatePassArm('))

    def test_targeted_observer_is_strict_bounded_and_does_not_select_other_fragments(self):
        self.execute(r'''
#include <cassert>
#include <string>
#include "HEADER"
int main() {
    VideoCore::TargetedFrameProbeSelection p;
    assert(!p.Select(1));
    assert(p.Parse("0x96b4876f, 7b95d387\n0Xeb610ff3\t574764e2"));
    assert(p.count == 4 && !p.Select(3));
    for (unsigned hash : {0x96b4876fu,0x7b95d387u,0xeb610ff3u,0x574764e2u}) {
        assert(p.Select(hash));
        for (unsigned i=0;i<10000;++i) assert(!p.Select(hash));
    }
    for (auto invalid : {"", " \t\n", "0", "-1", "+1", "0x", "1z", "1 2 3 4 5",
                         "1 0x1", "10000000000000000", "1 2 nope"}) {
        assert(!p.Parse(invalid) && p.count == 0 && !p.Select(1));
    }
    assert(!p.Parse(std::string(129,'1')) && p.count == 0);
    assert(!p.Parse(std::string_view{"1\0 2",4}) && p.count == 0);
    assert(p.Parse("ffffffffffffffff") && p.Select(~std::uint64_t{}));
    assert(p.Parse("1") && p.Select(1)); // new explicitly armed frame
}
'''.replace('HEADER', (ROOT/'funnel-arm/src/video_core/texture_cache/gpu_content_probe_policy.h').as_posix()))
        texture = (ROOT/'funnel-arm/src/video_core/texture_cache/texture_cache.cpp').read_text()
        reset = texture.split('void ExecutorGpuLateProbeResetLocked(',1)[1].split('\nu64 ExecutorGpuProbeEnvU64',1)[0]
        scoped = reset.split('#if !defined(LSX4_PS5_DESKTOP_PATH)',1)[1].split('#endif',1)[0]
        self.assertIn('"run-diagnostic-frame-fragments"', scoped)
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled(', scoped)
        self.assertIn('std::array<char, 129>', scoped)
        self.assertIn('if (readable) state.targeted.Parse(', scoped)
        self.assertIn('if (runtime.targeted_only) return false;', texture)
        raster = (ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_rasterizer.cpp').read_text()
        self.assertEqual(raster.count('pipeline->UsesGeometryInterpolation() ? 1u : 0u'), 2)
        self.assertIn('"argCPUReadable=%u argCPU=', raster)

    def test_repeated_armed_frames_have_frame_and_lifetime_binary_caps(self):
        self.execute(r'''
#include <cassert>
#include "HEADER"
int main() {
    VideoCore::FrameProbeBinaryBudget b;
    assert(!b.Claim(0));
    for (unsigned epoch=1;epoch<=4;++epoch) {
        for(unsigned i=0;i<8;++i) assert(b.Claim(epoch));
        for(unsigned i=0;i<1000;++i) assert(!b.Claim(epoch));
        assert(!b.Claim(epoch-1));
    }
    for(unsigned epoch=5;epoch<10000;++epoch) assert(!b.Claim(epoch));
    assert(b.total_count==32 && b.frame_count==8 && b.epoch==4);
}
'''.replace('HEADER', (ROOT/'funnel-arm/src/video_core/texture_cache/gpu_content_probe_policy.h').as_posix()))
        texture = (ROOT/'funnel-arm/src/video_core/texture_cache/texture_cache.cpp').read_text()
        reset = texture.split('void ExecutorGpuLateProbeResetLocked(',1)[1].split('\nu64 ExecutorGpuProbeEnvU64',1)[0]
        self.assertIn('if (state.epoch == epoch)', reset)
        self.assertIn('state.composition_only = Common::TitleScopedOptimizationMarkerEnabled(', reset)
        self.assertNotIn('binary_budget =', reset)
        self.assertIn('runtime.binary_budget.Claim(', texture)
        self.assertIn('backingFormat=%s', texture)

    def test_repeated_shader_occurrence_is_explicit_bounded_and_resets_per_frame(self):
        self.execute(r'''
#include <cassert>
#include "HEADER"
int main() {
    VideoCore::TargetedFrameProbeSelection p;
    assert(p.Parse("14819dbf@2 14819dbf@3 14819dbf@4 96b4876f"));
    assert(!p.Select(0x14819dbf));
    for (unsigned n=0;n<5000;++n) assert(!p.Select(0x123));
    assert(p.Select(0x14819dbf));
    assert(p.Select(0x14819dbf));
    assert(p.Select(0x96b4876f));
    assert(p.Select(0x14819dbf));
    for (unsigned n=0;n<10000;++n) assert(!p.Select(0x14819dbf));
    assert(p.Parse("f@4096"));
    for (unsigned n=1;n<4096;++n) assert(!p.Select(15));
    assert(p.Select(15));
    assert(!p.Select(15));
    assert(p.Parse("f@2"));
    assert(!p.Select(15) && p.Select(15));
    assert(p.Parse("f f@2"));
    assert(p.Select(15) && p.Select(15) && !p.Select(15));
    for (auto s : {"1@", "1@0", "1@-1", "1@+1", "1@4097", "1@0x2",
                   "1@2x", "1@2@3", "1@2 0x1@02", "1 1@1", "1@999999999999999999999"}) {
        assert(!p.Parse(s) && p.count==0 && !p.Select(1));
    }
}
'''.replace('HEADER', (ROOT/'funnel-arm/src/video_core/texture_cache/gpu_content_probe_policy.h').as_posix()))

    def test_python_fragment_selector_preserves_native_bounds_and_deduplication(self):
        import importlib.util
        source = ROOT.parent/'tlou-gold-vivo-20261006/aaa_fragment_selection.py'
        spec = importlib.util.spec_from_file_location('bounded_observer_selection', source)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.encode(['14819dbf@2','14819dbf@3','0X96b4876f']),
                         b'14819dbf@2 14819dbf@3 96b4876f\n')
        for values in ([],['1']*5,['1','1@1'],['1@2','0x1@02'],['0'],['1@0'],
                       ['1@4097'],['1@-1'],['1@2;reboot'],['1\n2'],['10000000000000000']):
            with self.assertRaises(ValueError): module.encode(values)
        self.assertEqual(module.encode(['f@4096']),b'f@4096\n')

    def test_observer_ignores_stale_mrt_slots(self):
        self.execute(r'''
#include <array>
#include <cassert>
#include "HEADER"
int main() {
    using VideoCore::ProbeColorAttachmentActive;
    // A three-target geometry pass followed by a single-target composition pass
    // leaves descriptors 1/2 populated, but they are not live attachments.
    const std::array<bool,8> bound{true,true,true,false,false,false,false,false};
    for (const unsigned mask : {7u,1u,0u,4u}) {
        unsigned count=0;
        for(unsigned i=0;i<bound.size();++i)
            count += ProbeColorAttachmentActive(i,mask,bound[i]);
        assert(count == (mask==7 ? 3u : mask==0 ? 0u : 1u));
    }
    assert(!ProbeColorAttachmentActive(0,1,false));
    assert(!ProbeColorAttachmentActive(32,~0u,true));
    assert(!ProbeColorAttachmentActive(~0u,~0u,true));
    VideoCore::CompositionProbeSelection p;
    assert(!p.Select(7,1,3,true,true,100,false));
    unsigned count=0;
    for(unsigned i=0;i<bound.size();++i)
        count+=ProbeColorAttachmentActive(i,1,bound[i]);
    assert(p.Select(1,2,count,true,false,3,false));
}
'''.replace('HEADER', (ROOT/'funnel-arm/src/video_core/texture_cache/gpu_content_probe_policy.h').as_posix()))
        raster = (ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_rasterizer.cpp').read_text()
        self.assertEqual(raster.count('VideoCore::ProbeColorAttachmentActive('), 2)
        self.assertEqual(raster.count('ExecutorSummarizeAttachments(cb_descs, db_desc,'), 2)

    def test_composition_observer_is_post_geometry_scoped_and_bounded(self):
        self.execute(r'''
#include <cassert>
#include "HEADER"
int main() {
    VideoCore::CompositionProbeSelection p;
    assert(!p.Select(1,1,1,true,false,3,false)); // no scene yet
    assert(!p.Select(1,1,3,true,true,64,false)); // observe, do not select scene
    assert(p.saw_geometry && p.count==0);
    assert(!p.Select(1,1,1,false,false,3,false)); // small target
    assert(!p.Select(1,1,1,true,true,3,false));
    assert(!p.Select(1,1,1,true,false,3,true));
    assert(!p.Select(1,1,1,true,false,0,false));
    assert(!p.Select(0,1,1,true,false,3,false));
    assert(!p.Select(1,0,1,true,false,3,false));
    assert(p.Select(1,1,1,true,false,3,false));
    assert(!p.Select(1,1,1,true,false,3,false));
    assert(p.Select(1,2,1,true,false,3,false)); // ping-pong reused by another pass
    for (unsigned i=3;i<=8;++i) assert(p.Select(1,i,1,true,false,3,false));
    for (unsigned i=9;i<10000;++i) assert(!p.Select(1,i,1,true,false,3,false));
    assert(p.count==8);
    p={};
    assert(!p.saw_geometry && p.count==0);
    assert(!p.Select(1,1,1,true,false,3,false));
}
'''.replace('HEADER', (ROOT/'funnel-arm/src/video_core/texture_cache/gpu_content_probe_policy.h').as_posix()))
        texture = (ROOT/'funnel-arm/src/video_core/texture_cache/texture_cache.cpp').read_text()
        reset = texture.split('void ExecutorGpuLateProbeResetLocked(',1)[1].split('\nu64 ExecutorGpuProbeEnvU64',1)[0]
        scoped = reset.split('#if !defined(LSX4_PS5_DESKTOP_PATH)',1)[1].split('#endif',1)[0]
        self.assertIn('"run-diagnostic-composition-images"', scoped)
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled(', scoped)
        self.assertIn('state.composition = {};', texture)

    def test_bound_buffer_observer_waits_invalidates_and_bounds_cpu_flat_input(self):
        source = (ROOT/'funnel-arm/src/video_core/buffer_cache/buffer_cache.cpp').read_text()
        start = source.index('void BufferCache::ExecutorProbeBoundGpuBuffer(')
        body = source[start:source.index('\n}\n',start)]
        finish = body.index('scheduler.Finish(')
        invalidate = body.index('download_buffer.InvalidateMappedRange(download_offset, probe_size)')
        compare = body.index('guest[i] != download[i]')
        flush = body.index('scheduler.FlushPendingBufferTransfersForRange(guest_addr, probe_size)')
        copy = body.index('cmdbuf.copyBuffer(bound_buffer,')
        self.assertLess(flush, copy)
        self.assertLess(copy, finish)
        self.assertIn('!defined(LSX4_PS5_DESKTOP_PATH)', body[:flush])
        self.assertIn('state_oracles.fetch_add(1, std::memory_order_relaxed) < 16', body)
        self.assertIn('registered->Handle() == bound_buffer', body)
        self.assertIn('memory_tracker->IsRegionSnapshotStale(guest_addr, probe_size)', body)
        self.assertNotIn('MarkRegionAsCpuModified(', body)
        self.assertLess(finish, invalidate)
        self.assertLess(invalidate, compare)
        self.assertIn('expected_cpu.empty() ? memory->ClampRangeSize(guest_addr, size)', body)
        self.assertIn('std::min<u64>({size, MaxProbeBytes, readable_size})', body)
        self.assertIn('LateFrameCaptureActive()', body)
        self.assertIn('late_oracles.fetch_add(1, std::memory_order_relaxed) < 16', body)
        raster = (ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_rasterizer.cpp').read_text()
        start = raster.index('if (executor_gpu_probe_buffers && executor_gpu_probe_late &&')
        flat = raster[start:raster.index('\n#endif',start)]
        self.assertIn('!defined(LSX4_PS5_DESKTOP_PATH)',raster[start-65:start])
        self.assertIn('Shader::LogicalStage::Vertex',flat)
        self.assertIn('Shader::BufferType::Flatbuf',flat)
        self.assertIn('std::min<size_t>(128, flat.size())',flat)
        self.assertIn('host.range >= bytes',flat)
        self.assertIn('host.offset, "vs_flat"',flat)

    def test_geometry_observation_is_scoped_bounded_and_not_a_readback(self):
        raster = (ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_rasterizer.cpp').read_text()
        start = raster.index('// Bounded observation only: CPU/backing samples')
        observation = raster[start:raster.index('\n#endif', start)]
        self.assertIn('!defined(LSX4_PS5_DESKTOP_PATH)', raster[start-90:start])
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled(', observation)
        self.assertIn('"run-diagnostic-gpu-content-images"', observation)
        self.assertIn('executor_gpu_probe_late && regs.num_indices > 3', observation)
        self.assertIn('geometry_evidence_programs.Claim(vs_info.pgm_hash,', observation)
        self.assertIn('texture_cache.ExecutorGpuTargetedFrameProbeActive(), executor_gpu_probe_selected)', observation)
        self.assertIn('static thread_local GeometryEvidencePrograms', observation)
        self.assertIn('std::min<size_t>(128, flat.size())', observation)
        self.assertIn('std::array<u32, 16> words', observation)
        self.assertIn('std::min<size_t>(3, guest_buffers.size())', observation)
        self.assertIn('std::min<size_t>(4, vs_info.buffers.size())', observation)
        self.assertIn('AcquireSnapshotReadGuard()', observation)
        self.assertIn('TryCopyBackingMemory(guard, address, words.data(), bytes)', observation)
        self.assertIn('GEOMETRY_CPU', observation)
        for forbidden in ('scheduler.Finish(', 'SetBackingSamples(', 'WriteMemory(',
                          'regs.num_indices =', 'ResetBindings(', 'return;'):
            self.assertNotIn(forbidden, observation)

    def test_geometry_program_budget_is_distinct_and_bounded(self):
        raster = (ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_rasterizer.cpp').read_text()
        start = raster.index('    struct GeometryEvidencePrograms {')
        policy = raster[start:raster.index('\n    static thread_local', start)]
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
using u64 = std::uint64_t;
using u32 = std::uint32_t;
POLICY
int main() {
    GeometryEvidencePrograms state;
    assert(state.Claim(0)); // zero is a valid hash, not an empty sentinel
    for (int i = 0; i < 100000; ++i) assert(!state.Claim(0));
    assert(state.Claim(17));
    assert(state.Claim(42));
    assert(state.Claim(~u64{}));
    for (u64 i = 0; i < 100000; ++i) assert(!state.Claim(i));
    assert(state.count == 4);
    assert(state.hashes[0] == 0 && state.hashes[1] == 17);
    assert(state.hashes[2] == 42 && state.hashes[3] == ~u64{});
    GeometryEvidencePrograms targeted;
    // Targeted observations spend the same four-record lifetime budget only
    // on explicitly selected occurrences, including repeated shader programs.
    for (u64 i=0;i<100000;++i) assert(!targeted.Claim(i, true, false));
    assert(targeted.count == 0);
    for (unsigned i=0;i<4;++i) assert(targeted.Claim(42, true, true));
    for (unsigned i=0;i<100000;++i) assert(!targeted.Claim(42, true, true));
    assert(targeted.count == 4);
    assert(!targeted.Claim(17)); // changing mode cannot replenish the budget
}
'''.replace('POLICY', policy))

    def test_bc_payload_is_block_sized_and_bounded_without_overflow(self):
        self.execute(r'''
#include <cassert>
#include <limits>
#include "HEADER"
int main() {
    using VideoCore::BlockProbeByteSize;
    assert(BlockProbeByteSize(1, 1, 64) == 8);
    assert(BlockProbeByteSize(5, 7, 128) == 64);
    assert(BlockProbeByteSize(256, 256, 128) == 65536);
    assert(BlockProbeByteSize(4096, 4096, 128) == 16ull * 1024 * 1024);
    assert(BlockProbeByteSize(4097, 4096, 128) == 0);
    assert(BlockProbeByteSize(0, 256, 128) == 0);
    assert(BlockProbeByteSize(256, 0, 64) == 0);
    assert(BlockProbeByteSize(256, 256, 32) == 0);
    assert(BlockProbeByteSize(~0u, ~0u, 128) == 0);
}
'''.replace('HEADER', (ROOT / 'funnel-arm/src/video_core/texture_cache/gpu_content_probe_policy.h').as_posix()))

    def test_block_observer_requires_title_scope_and_never_changes_backing(self):
        texture = (ROOT / 'funnel-arm/src/video_core/texture_cache/texture_cache.cpp').read_text()
        gate = texture[texture.index('bool TextureCache::ExecutorGpuSampledBlockProbeEnabled()'):]
        gate = gate[:gate.index('bool TextureCache::ExecutorGpuContentProbeEnabled()')]
        self.assertIn('!defined(LSX4_PS5_DESKTOP_PATH)', gate)
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled(', gate)
        self.assertIn('run-diagnostic-sampled-block-images', gate)
        self.assertIn('LateFrameCaptureActive()', gate)
        self.assertIn('!image.backing->subresource_states.empty()', texture)
        self.assertIn('.bufferRowLength = block_copy ? 0u : image.info.pitch', texture)
        self.assertIn('block_probe_count == block_probe_uids.size()', texture)
        self.assertIn('std::array<u64, 8> block_probe_uids', texture)
        raster = (ROOT / 'funnel-arm/src/video_core/renderer_vulkan/vk_rasterizer.cpp').read_text()
        self.assertEqual(raster.count('!executor_gpu_probe_late || texture_cache.ExecutorGpuSampledBlockProbeEnabled()'), 2)
        sharp = raster[raster.index('// Capture the original descriptor alongside'):]
        sharp = sharp[:sharp.index('if (texture_cache.ExecutorGpuContentProbeEnabled()')]
        self.assertIn('ExecutorGpuSampledBlockProbeEnabled()', sharp)
        self.assertIn('std::array<u64, 64> sampled_sharp_uids', sharp)
        self.assertIn('sampled_sharp_count < sampled_sharp_uids.size()', sharp)
        self.assertIn('AmdGpu::RenderWaveTrace::LateEvidence(', sharp)
        self.assertIn('static_assert(sizeof(words) == sizeof(tsharp))', sharp)
        self.assertIn('std::memcpy(words.data(), &tsharp, sizeof(tsharp))', sharp)
        self.assertNotIn('tsharp.base_address =', sharp)

    def test_promoted_msaa_cannot_be_copied_to_buffer(self):
        self.execute(r'''
#include <cassert>
#include "HEADER"
int main() {
    for (unsigned guest : {0u, 1u, 2u, 4u, 8u}) {
        for (unsigned backing : {0u, 1u, 2u, 4u, 8u}) {
            assert(VideoCore::CanCopyProbeImageToBuffer(guest, backing) ==
                   (guest == 1 && backing == 1));
        }
    }
}
'''.replace('#include <cassert>', '#include <cassert>\n#include <initializer_list>')
   .replace('HEADER', (ROOT / 'funnel-arm/src/video_core/texture_cache/gpu_content_probe_policy.h').as_posix()))

    def test_exclusive_bounded_and_explicit_completion(self):
        self.execute(r'''
#include <cassert>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <string>
#include "HEADER"
int main() {
    auto path = std::filesystem::temp_directory_path() /
        ("lsx4-evidence-" + std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
    Common::BoundedDiagnosticFile out;
    out.Write("inactive");
    assert(!std::filesystem::exists(path));
    assert(out.Begin(path.string().c_str()));
    assert(!out.Begin(path.string().c_str()));
    const std::string long_line(4096, 'a');
    for (int i = 0; i < 200; ++i) out.Write("%s", long_line.c_str());
    out.End(true);
    std::ifstream input(path, std::ios::binary);
    std::string data{std::istreambuf_iterator<char>{input}, {}};
    input.close();
    assert(data.size() < 263000);
    assert(data.ends_with("END completed=1 records=128\n"));
    assert(!out.Begin(path.string().c_str())); // cannot overwrite evidence
    std::filesystem::remove(path);
}
'''.replace('HEADER', (ROOT / 'funnel-arm/src/common/bounded_diagnostic_file.h').as_posix()))

    def test_opt_in_only_and_completed_readback(self):
        wave = (ROOT / 'funnel-arm/src/video_core/amdgpu/render_wave_trace.h').read_text()
        self.assertIn('Common::TitleScopedOptimizationMarkerEnabled(\n        "run-diagnostic-gpu-content-images")', wave)
        self.assertIn('LateEvidenceFile().End(true)', wave)
        texture = (ROOT / 'funnel-arm/src/video_core/texture_cache/texture_cache.cpp').read_text()
        self.assertIn('runtime.binary_budget.Claim(AmdGpu::RenderWaveTrace::LateFrameCaptureEpoch())', texture)
        claim = texture.split('const auto claim_binary = [&]',1)[1].split('char path[256]',1)[0]
        self.assertIn('std::scoped_lock lock{runtime.mutex}', claim)
        self.assertIn('claim_binary())', claim)
        self.assertIn('download_size <= 16ull * 1024 * 1024', texture)
        self.assertIn('dump_probe_images && AmdGpu::RenderWaveTrace::LateFrameCaptureActive()', texture)
        self.assertIn('CanCopyProbeImageToBuffer(image.info.num_samples, backing_samples)', texture)
        self.assertIn('guestSamples=%u backingSamples=%u', texture)
        self.assertIn('late_evidence_draws.fetch_add(1, std::memory_order_relaxed) < 16', wave)
        probe = texture[texture.index('void TextureCache::ExecutorGpuContentProbe(ImageId'):]
        probe = probe[:probe.index('void TextureCache::', 10)]
        self.assertNotIn('SetBackingSamples(', probe)
        self.assertIn('resolve_color = dump_probe_images && late_capture', probe)
        self.assertIn('resolved_probe_images.fetch_add(1, std::memory_order_relaxed) >= 8', probe)
        self.assertIn('cmdbuf.copyImageToBuffer(readback_image,', probe)
        self.assertLess(probe.index('cmdbuf.resolveImage('), probe.index('cmdbuf.copyImageToBuffer('))
        self.assertIn('scheduler.Finish(Vulkan::Scheduler::ExecutorFinishReason::TextureProbe)', probe)
        finish = probe.index('scheduler.Finish(Vulkan::Scheduler::ExecutorFinishReason::TextureProbe)')
        invalidate = probe.index('download_buffer.InvalidateMappedRange(offset, download_size)')
        read = probe.index('const auto* bytes = reinterpret_cast<const u8*>(download)')
        self.assertLess(finish, invalidate)
        self.assertLess(invalidate, read)


if __name__ == '__main__':
    unittest.main()
