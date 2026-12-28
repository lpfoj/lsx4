"""Execute the production cache guard against guest code-address reuse."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]


class ShaderIdentityReuse(unittest.TestCase):
    def test_reused_address_cannot_keep_old_length_and_hash(self):
        pipeline = (ROOT / "funnel-arm/src/video_core/renderer_vulkan/vk_pipeline_cache.cpp").read_text()
        regs = (ROOT / "funnel-arm/src/video_core/amdgpu/regs_shader.h").read_text()
        binary_info = regs.split("struct BinaryInfo {", 1)[1].split("enum class FpRoundMode", 1)[0]
        guard = pipeline.split("static bool ShaderBinaryIdentityMatches(", 1)[1].split(
            "std::optional<Shader::ShaderParams> PipelineCache::GetShaderParams(", 1)[0]
        source = """#include <array>
#include <cstdint>
#include <cstring>
#include <cassert>
using u8 = std::uint8_t;
using u32 = std::uint32_t;
using u64 = std::uint64_t;
namespace AmdGpu {
struct BinaryInfo {
""" + binary_info + """
static constexpr size_t ShaderBinaryProbeBytes = 0x10000 + sizeof(BinaryInfo);
}
static bool ShaderBinaryIdentityMatches(
""" + guard + r"""
int main() {
    std::array<u32, AmdGpu::ShaderBinaryProbeBytes / 4 + 1> words{};
    auto publish = [&](u32 offset_words, u32 length, u64 hash) {
        words[0] = 0xBEEB03FF;
        words[1] = offset_words;
        AmdGpu::BinaryInfo info{};
        info.signature = AmdGpu::BinaryInfo::signature_ref;
        info.length = length;
        info.shader_hash = hash;
        std::memcpy(reinterpret_cast<u8*>(words.data()) + (u64(offset_words) + 1) * 8,
                    &info, sizeof(info));
    };
    // Actual Broforce dump: metadata offset changes from 0x25 to 0x29;
    // the cached 244-byte span ends inside the new shader's 64-bit EXP.
    constexpr u64 old_hash = 0x3c3b9585a5aef5d6ULL;
    publish(0x25, 244, old_hash);
    assert(ShaderBinaryIdentityMatches(words.data(), 244, old_hash));
    publish(0x29, 276, old_hash + 1);
    assert(!ShaderBinaryIdentityMatches(words.data(), 244, old_hash));
    assert(ShaderBinaryIdentityMatches(words.data(), 276, old_hash + 1));
    // Same length/header offset still requires the content identity to match.
    publish(0x29, 276, old_hash + 2);
    assert(!ShaderBinaryIdentityMatches(words.data(), 276, old_hash + 1));
    assert(ShaderBinaryIdentityMatches(words.data(), 276, old_hash + 2));
    words[1] = 0xffffffff;
    assert(!ShaderBinaryIdentityMatches(words.data(), 276, old_hash + 2));
    words[1] = 0x2000;
    assert(!ShaderBinaryIdentityMatches(words.data(), 276, old_hash + 2));
    words[0] = 0;
    assert(!ShaderBinaryIdentityMatches(words.data(), 276, old_hash + 2));
    publish(0x29, 276, old_hash + 2);
    reinterpret_cast<u8*>(words.data())[(0x29 + 1) * 8] = 0;
    assert(!ShaderBinaryIdentityMatches(words.data(), 276, old_hash + 2));
}
"""
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix="lsx4-shader-identity-") as directory:
            cpp = Path(directory) / "test.cpp"
            exe = Path(directory) / "test.exe"
            cpp.write_text(source)
            options = [str(cpp), f"/Fe:{exe}"] if msvc else [str(cpp), "-o", str(exe)]
            subprocess.run(compiler + options, cwd=directory, env=env, check=True,
                           capture_output=True, text=True)
            subprocess.run([str(exe)], check=True, capture_output=True, text=True)

    def test_both_cache_routes_validate_and_preserve_sequence(self):
        source = (ROOT / "funnel-arm/src/video_core/renderer_vulkan/vk_pipeline_cache.cpp").read_text()
        lookup = source.split("PipelineCache::GetShaderParams(", 1)[1].split(
            "void PipelineCache::InvalidateShaderIdentityRange(", 1)[0]
        self.assertEqual(lookup.count("ShaderBinaryIdentityMatches(code,"), 2)
        self.assertNotIn(".invalidation_sequence = CaptureCpuInvalidationSequence()", lookup)
        self.assertNotIn("CUSA", lookup)


if __name__ == "__main__":
    unittest.main()
