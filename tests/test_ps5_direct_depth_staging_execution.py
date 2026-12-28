"""No staging allocation for a proved GPU-only direct read, never fake bytes."""
from pathlib import Path
import hashlib
import json
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'src/executor/ps5_desktop'


def before_r73_presenter(source):
    if b'gen5_frame_queue_policy.h' in source:
        from tests.test_ps5_frame_queue_policy_execution import before_r74_presenter
        source = before_r74_presenter(source)
    old = source
    def remove(text):
        nonlocal old
        assert old.count(text.encode()) == 1
        old = old.replace(text.encode(), b'')
    remove('#include "executor/ps5_desktop/gen5_direct_depth_staging.h"\n')
    remove('    bool direct_depth_staging_omission{};\n')
    remove('        bool direct_depth_staging_omitted{}; // No CPU buffer is a source or observer of this admitted binding.\n')
    remove('        presenter.direct_depth_staging_omission = presenter.reference_combat_flow &&\n'
           '            Ps5TitleScopedDiagnosticEnabled("diag-ps5-direct-depth-staging-scoped");\n')
    text = old.decode()
    begin = text.index('#if defined(LSX4_PS5_DESKTOP_PATH)\n    const auto may_omit_direct_depth_staging =')
    end = text.index('#endif\n', begin) + len('#endif\n')
    remove(text[begin:end])
    text = old.decode()
    begin = text.index('        for (std::size_t index = 0; index < images.size(); ++index) {\n'
                       '            auto& image = images[index];\n'
                       '            image.direct_depth_staging_omitted =')
    end = text.index('            if (image.linear_upload_pin ||', begin)
    replacement = b'        for (auto& image : images) {\n'
    old = old[:begin] + replacement + old[end:]
    remove('            if (native.direct_depth_staging_omitted && !may_omit_direct_depth_staging(native, guest)) return false;\n')
    remove('        if (native.direct_depth_staging_omitted && !may_omit_direct_depth_staging(native, guest)) {\n'
           '            cleanup(); return reject("direct-depth-staging-owner-changed");\n        }\n')
    return old


class DirectDepthStaging(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_every_single_missing_lifetime_and_cpu_observer_refuses(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "' +
                     (BASE / 'gen5_direct_depth_staging.h').as_posix() + '"\n' + r'''
#include <array>
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){using P=Gen5DirectDepthStagingProof;
 P valid{true,true,false,false,true,true,true,true,true,true,true,true,true,false,false,false,false,false,false,false,false};
 assert(OmitGen5DirectDepthStaging(valid));
 const std::array required{&P::selected,&P::native_domain,&P::direct_depth,&P::retained_hit,&P::retained_sampled,
  &P::source_pin,&P::image,&P::memory,&P::view,&P::depth_only_aspect,&P::read};
 for(auto field:required){auto p=valid;p.*field=false;assert(!OmitGen5DirectDepthStaging(p));}
 const std::array forbidden{&P::cpu_capture,&P::gpu_validation,&P::written,&P::atomic,&P::color_copy,
  &P::mutable_feedback,&P::buffer_source,&P::linear_source,&P::zero_source,&P::fresh_source};
 for(auto field:forbidden){auto p=valid;p.*field=true;assert(!OmitGen5DirectDepthStaging(p));}
 assert(!OmitGen5DirectDepthStaging({}));}
''')

    def test_exact_immediate_r72_and_ps4_header_absent(self):
        from tests.test_ps5_gpu_content_ps4_isolation_execution import GpuContentPs4Isolation
        source = (BASE / 'vulkan_presenter.cpp').read_bytes()
        old = before_r73_presenter(source)
        manifest = Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-sons-r72-20261028/source-inputs-after.json')
        self.assertEqual(hashlib.sha256(old).hexdigest(),
                         json.loads(manifest.read_text())['src/executor/ps5_desktop/vulkan_presenter.cpp'])
        pp = GpuContentPs4Isolation()
        self.assertEqual(pp.preprocess(old.decode()), pp.preprocess(source.decode()))
        self.assertEqual(pp.preprocess((BASE / 'gen5_direct_depth_staging.h').read_text()), [])

    def test_original_source_pin_dependency_and_cpu_observer_checks_remain(self):
        text = (BASE / 'vulkan_presenter.cpp').read_text()
        self.assertIn('Ps5TitleScopedDiagnosticEnabled("diag-ps5-direct-depth-staging-scoped")', text)
        upload = support.block(text, '    const auto upload_guest_image =')
        self.assertLess(upload.index('may_omit_direct_depth_staging(native, guest)'), upload.index('if (native.depth_sample_pin) return true;'))
        self.assertIn('if (images[index].depth_sample_pin) continue;', text)
        self.assertIn('native.direct_depth_binding && !native.mutable_depth_feedback && !RecordGen5QueuedSampledDependency', text)
        self.assertIn('if(native.retained_sampled && native.retained_hit)continue;', text)
        self.assertIn('queued_pin(image.depth_sample_pin,&Gen5DeferredDrawResources::queued_sampled_pins)', text)
        self.assertIn('if (!guest.written && !guest.atomic)', text)


if __name__ == '__main__':
    unittest.main()
