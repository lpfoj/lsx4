"""Regression contract for tagged SGPR fetch-code pointers (Perfect Universe)."""
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "funnel-arm/src/shader_recompiler/frontend/fetch_shader.cpp").read_text()
RESOLVER = SOURCE.split("const u32* GetFetchShaderCode(", 1)[1].split(
    "std::optional<FetchShaderData> ParseFetchShader", 1
)[0]


class FetchShaderAddressContract(unittest.TestCase):
    def test_decode_precedes_native_pointer_conversion(self):
        self.assertIn("std::memcpy(&address,", RESOLVER)
        self.assertLess(RESOLVER.index("address &= "),
                        RESOLVER.index("reinterpret_cast<const u32*>(address)"))
        self.assertNotIn("std::memcpy(&code,", RESOLVER)

    def test_crash_address_and_all_upper_bits(self):


        mask = int(re.search(r"address &= (0x[0-9a-fA-F]+)ULL", RESOLVER)[1], 16)
        self.assertEqual(0x001000030100F59C & mask, 0x000000030100F59C)
        for address in (0, 4, 0x30100F59C, 0x800000000000, 0xFFFFFFFFFFFC):
            self.assertEqual(address & mask, address)
            for bit in range(48, 64):
                self.assertEqual((address | (1 << bit)) & mask, address)

    def test_parser_and_cache_use_shared_resolver(self):
        self.assertIn("GetFetchShaderCode(info, info.fetch_shader_sgpr_base)", SOURCE)
        cache = (ROOT / "funnel-arm/src/video_core/renderer_vulkan/vk_pipeline_cache.cpp").read_text()
        cache = cache.split("PipelineCache::ResolveFetchShader(", 1)[1].split(
            "PipelineCache::GetGraphicsPipeline(", 1)[0]
        self.assertIn("GetFetchShaderCode(info, info.fetch_shader_sgpr_base)", cache)
        translator = (ROOT / "funnel-arm/src/shader_recompiler/frontend/translate/translate.cpp").read_text()
        self.assertIn("GetFetchShaderCode(info, code_sgpr_base)", translator)

    def test_no_title_or_backend_workaround(self):
        self.assertNotIn("CUSA", RESOLVER)
        self.assertNotIn("FEX", RESOLVER)
        mask_position = RESOLVER.index("address &= ")
        self.assertLess(mask_position, RESOLVER.index("#if defined(__ANDROID__)"))


if __name__ == "__main__":
    unittest.main()
