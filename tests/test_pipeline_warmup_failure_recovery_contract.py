"""A failed disk-cache restoration must not suppress live compilation."""
import pathlib
import re
import unittest

from tests.test_pipeline_warmup_runtime_info_contract import cpp_function

ROOT = pathlib.Path(__file__).resolve().parents[1]
VK = ROOT / "funnel-arm/src/video_core/renderer_vulkan"
SERIAL = (VK / "vk_pipeline_serialization.cpp").read_text(encoding="utf-8")
CACHE = (VK / "vk_pipeline_cache.cpp").read_text(encoding="utf-8")


class WarmupFailureRecoveryContract(unittest.TestCase):
    def test_serial_restore_failure_leaves_cache_miss(self):
        for kind, key in (("Compute", "compute"), ("Graphics", "graphics")):
            body = cpp_function(SERIAL, f"bool PipelineCache::Load{kind}Pipeline")
            self.assertNotIn("RecordInvalid(", body)
            self.assertIn(f"{key}_pipelines.erase({key}_key)", body)
            self.assertIn(f"RecordValid({key}_key)", body)

    def test_background_failed_products_are_never_published(self):
        body = cpp_function(SERIAL, "bool PipelineCache::LoadIsolatedWarmUpPipeline")
        self.assertNotIn("RecordInvalid(", body)
        checks = list(re.finditer(r"if \(!valid \|\| IsKnownInvalid\(key\)\) \{", body))
        self.assertEqual(len(checks), 2)
        for check in checks:
            failure = cpp_function(body[check.start():], "if (!valid")
            self.assertIn("return false;", failure)
            self.assertNotIn("try_emplace", failure)
        self.assertEqual(body.count("RecordValid(key)"), 2)
        self.assertEqual(body.count("pipeline_it.value() = std::move(warmed_pipeline)"), 2)

    def test_actual_live_build_failures_remain_negatively_cached(self):
        for kind, key in (("Compute", "compute"), ("Graphics", "graphics")):
            body = cpp_function(CACHE, f"const {kind}Pipeline* PipelineCache::Get{kind}Pipeline")
            self.assertIn(f"RecordInvalid({key}_key)", body)
            self.assertIn(f"IsKnownInvalid({key}_key)", body)

    def test_legacy_mixed_provenance_negative_decisions_are_not_reused(self):
        version = re.search(r"PipelineNegativeCacheVersion = (\d+);", SERIAL)
        self.assertIsNotNone(version)
        self.assertGreaterEqual(int(version.group(1)), 3)
        self.assertIn("header.format_version != PipelineNegativeCacheVersion", SERIAL)


if __name__ == "__main__":
    unittest.main()
