"""Execute bounded byte-exact noncanonical identity, including code-address reuse."""
from pathlib import Path
import unittest
from test_exact_snapshot_retry_execution import ExactSnapshotRetry

ROOT = Path(__file__).resolve().parents[1]

class ExactShaderIdentity(unittest.TestCase):
    execute = ExactSnapshotRetry.execute

    def test_exact_bytes_and_bounds(self):
        header = (ROOT/'funnel-arm/src/video_core/renderer_vulkan/shader_identity_snapshot.h').read_text()
        header = header.replace('#pragma once', '').replace('#include "common/types.h"',
            '#include <cstdint>\nusing u8=uint8_t; using u32=uint32_t;')
        self.execute(header + r'''
#include <array>
#include <cassert>
#include <limits>
int main() {
    using namespace Vulkan;
    std::array<u32, 2048> code{};
    code[0]=0xbefc0304; // Observed TLOU noncanonical first instruction.
    auto snapshot=CaptureExactShaderIdentity(code.data(),168,208,32);
    assert(snapshot.size()==240);
    assert(ExactShaderIdentityMatches(code.data(),snapshot));
    // Every byte of code, intervening padding, and metadata is part of proof.
    auto* bytes=reinterpret_cast<u8*>(code.data());
    for(size_t i=0;i<snapshot.size();++i) {
        bytes[i]^=1;
        assert(!ExactShaderIdentityMatches(code.data(),snapshot));
        bytes[i]^=1;
    }
    bytes[240]^=1;
    assert(ExactShaderIdentityMatches(code.data(),snapshot));
    assert(!ExactShaderIdentityMatches(code.data(),{}));
    assert(CaptureExactShaderIdentity(nullptr,168,208,32).empty());
    assert(CaptureExactShaderIdentity(code.data(),0,208,32).empty());
    assert(CaptureExactShaderIdentity(code.data(),4097,208,32).empty());
    assert(CaptureExactShaderIdentity(code.data(),168,SIZE_MAX,32).empty());
    assert(CaptureExactShaderIdentity(code.data(),168,4090,32).empty());
    assert(CaptureExactShaderIdentity(code.data(),4096,4064,32).size()==4096);
    code[0]=0xBEEB03FF;
    assert(CaptureExactShaderIdentity(code.data(),168,208,32).empty());
}
''')

    def test_invalidation_and_metadata_race_guards_remain(self):
        source=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_pipeline_cache.cpp').read_text()
        body=source.split('PipelineCache::GetShaderParams(',1)[1].split(
            'void PipelineCache::InvalidateShaderIdentityRange(',1)[0]
        self.assertEqual(body.count('ExactShaderIdentityMatches(code,'),2)
        self.assertEqual(body.count('.exact_noncanonical_identity = std::move(exact_identity)'),2)
        self.assertIn('captured.shader_hash != params.hash',body)
        self.assertIn('captured.length != params.code.size_bytes()',body)
        self.assertEqual(body.count('auto exact_identity = capture_exact_identity(*params)'),2)
        self.assertGreaterEqual(body.count('WasCpuRangeInvalidatedSinceLocked('),4)
        self.assertIn('run-enable-exact-noncanonical-shader-identity',source)
        self.assertNotIn('CUSA',body)

if __name__=='__main__':
    unittest.main()
