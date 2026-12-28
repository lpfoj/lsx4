"""Execute the production exact cache-admission predicate, not a copy."""
import os
import pathlib
import subprocess
import tempfile
import unittest

from tests.test_ps4_shader_mbcnt_execution import compiler_command
from tests.test_pipeline_warmup_runtime_info_contract import cpp_function

ROOT = pathlib.Path(__file__).resolve().parents[1]
VK = ROOT / "funnel-arm/src/video_core/renderer_vulkan"


class WarmupSpecializationIdentityTests(unittest.TestCase):
    def test_exact_fields_and_resource_lengths(self):
        header = (VK / "vk_warmup_specialization_contract.h").as_posix()
        source = r'''
#include <bitset>
#include <optional>
#include <vector>
#include <cstdio>
#include <stdexcept>
#include "HEADER"
struct Runtime {
    enum class Stage { Vertex, Compute } stage = Stage::Compute;
    int num_user_data = 4, num_input_vgprs = 5, num_allocated_vgprs = 6;
    int fp_denorm_mode32 = 0, fp_round_mode32 = 0, payload = 7;
    struct { int shared_memory_size = 1024; } cs_info;
    bool operator==(const Runtime& other) const { return payload == other.payload; }
};
struct Spec {
    int start = 4;
    Runtime runtime_info;
    std::bitset<128> bitset{};
    std::optional<int> fetch_shader_data = 6;
    std::vector<int> vs_attribs{7}, buffers{8}, images{9}, fmasks{10}, samplers{11};
};
int main() {
    Spec base;
    using Vulkan::ExactWarmUpSpecializationMatches;
    if (!ExactWarmUpSpecializationMatches(base, base)) return 1;
    int cases = 0;
    auto reject = [&](const Spec& changed) {
        if (ExactWarmUpSpecializationMatches(base, changed) ||
            ExactWarmUpSpecializationMatches(changed, base))
            throw std::runtime_error("cache identity collision");
        ++cases;
    };
    auto changed = base; changed.start++; reject(changed);
    changed = base; changed.runtime_info.payload++; reject(changed);
    changed = base; changed.runtime_info.stage = Runtime::Stage::Vertex; reject(changed);
    for (auto member : {&Runtime::num_user_data, &Runtime::num_input_vgprs,
                        &Runtime::num_allocated_vgprs, &Runtime::fp_denorm_mode32,
                        &Runtime::fp_round_mode32}) {
        changed = base; (changed.runtime_info.*member)++; reject(changed);
    }
    changed = base; changed.runtime_info.cs_info.shared_memory_size++; reject(changed);
    changed = base; changed.bitset.set(127); reject(changed);
    changed = base; changed.fetch_shader_data.reset(); reject(changed);
    changed = base; changed.fetch_shader_data = 99; reject(changed);
    for (auto member : {&Spec::vs_attribs, &Spec::buffers, &Spec::images,
                        &Spec::fmasks, &Spec::samplers}) {
        changed = base; (changed.*member)[0]++; reject(changed);
        changed = base; (changed.*member).clear(); reject(changed);
        changed = base; (changed.*member).push_back(0); reject(changed);
    }
    std::printf("exact warmup specialization cases=%d PASS\n", cases);
}
'''.replace("HEADER", header)
        command, environment, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix="lsx4-warmup-identity-") as temporary:
            directory = pathlib.Path(temporary)
            cpp = directory / "identity.cpp"
            executable = directory / ("identity.exe" if os.name == "nt" else "identity")
            cpp.write_text(source, encoding="utf-8")
            arguments = command + [str(cpp)]
            arguments += [f"/Fe:{executable}"] if msvc else ["-o", str(executable)]
            compiled = subprocess.run(arguments, cwd=directory, env=environment,
                                      text=True, capture_output=True)
            self.assertEqual(compiled.returncode, 0, compiled.stdout + compiled.stderr)
            result = subprocess.run([str(executable)], text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("cases=27 PASS", result.stdout)
            print(result.stdout.strip())

    def test_validation_precedes_first_pipeline_use_and_rebuilds_on_mismatch(self):
        cache = (VK / "vk_pipeline_cache.cpp").read_text(encoding="utf-8")
        serial = (VK / "vk_pipeline_serialization.cpp").read_text(encoding="utf-8")
        warm = cpp_function(serial, "bool PipelineCache::LoadIsolatedWarmUpPipeline")
        self.assertEqual(warm.count("RequireWarmUpValidation()"), 2)
        self.assertIn("owned_infos.specializations[stage] = std::move(spec)", warm)
        for kind, key in (("Graphics", "graphics"), ("Compute", "compute")):
            lookup = cpp_function(cache, f"const {kind}Pipeline* PipelineCache::Get{kind}Pipeline")
            validation = cpp_function(lookup, f"if (it != {key}_pipelines.end() && it->second &&")
            self.assertIn("NeedsWarmUpValidation()", validation)
            self.assertIn("WarmUpMatchesLiveStages", validation)
            self.assertIn("AcceptWarmUpValidation()", validation)
            self.assertIn(f"{key}_pipelines.erase(it)", validation)
            self.assertIn(f"it = {key}_pipelines.end()", validation)
            self.assertNotIn("RecordInvalid", validation)
            self.assertLess(lookup.index("NeedsWarmUpValidation()"), lookup.rindex("RebindStageInfo"))
        compare = cpp_function(cache, "bool PipelineCache::WarmUpMatchesLiveStages")
        for required in ("pgm_hash", "l_stage", "module.info.get() == live_info",
                         "module.module == modules[stage]", "ExactWarmUpSpecializationMatches"):
            self.assertIn(required, compare)
        for forbidden in ("WaitIdle", "Submit", "CUSA", "getenv", "access("):
            self.assertNotIn(forbidden, compare)


if __name__ == "__main__":
    unittest.main()
