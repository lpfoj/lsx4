"""Execute sparse candidate lookup with exact pipeline/shader verification."""
import unittest
from pathlib import Path
from tests import test_ps5_graphics_pipeline_bundle_cache_execution as support


class FingerprintPipeline(unittest.TestCase):
    def test_actual_selection_is_title_locked_reference_flow_and_default_off(self):
        text = (Path(__file__).resolve().parents[1]/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        start = text.index('    presenter.graphics_pipeline_fingerprint_lookup =')
        selection = text[start:text.index(';', start)+1]
        self.assertIn('Ps5TitleScopedDiagnosticEnabled("diag-ps5-fingerprint-pipeline-scoped")', selection)
        support.GraphicsPipelineBundleCache.execute(self, r'''
#include <string>
std::string g_pipeline_cache_title;
bool selected{};
bool Ps5TitleScopedDiagnosticEnabled(const char* key) {
 assert(std::string(key)=="diag-ps5-fingerprint-pipeline-scoped"); return selected;
}
struct Presenter {bool reference_combat_flow{}, graphics_pipeline_fingerprint_lookup{};};
void refresh(Presenter& presenter) {
SELECTION
}
int main() {
 Presenter p;
 for(auto title : {"PPSA28997", "PPSA02929", "PPSA03061", "", "PPSA289970"})
  for(bool flow : {false,true})for(bool enabled : {false,true}) {
   g_pipeline_cache_title=title;p.reference_combat_flow=flow;selected=enabled;refresh(p);
   assert(p.graphics_pipeline_fingerprint_lookup==(g_pipeline_cache_title=="PPSA28997"&&flow&&enabled));
  }
}
'''.replace('SELECTION', selection))

    def test_collision_policy_device_and_allocation_free_warm_hit(self):
        support.GraphicsPipelineBundleCache.execute(self, r'''
Gen5GraphicsPipelineBundlePin Pin(const Fixture& f, unsigned serial) {
    auto p = std::make_shared<Gen5GraphicsPipelineBundle>();
    p->device = f.device; p->device_generation = f.generation;
    p->pipeline = handle<VkPipeline>(serial); p->pipeline_layout = handle<VkPipelineLayout>(serial + 1);
    p->render_pass = handle<VkRenderPass>(serial + 2);
    p->set_layouts = {handle<VkDescriptorSetLayout>(serial + 3), handle<VkDescriptorSetLayout>(serial + 4)};
    p->modules = {handle<VkShaderModule>(serial + 5), handle<VkShaderModule>(serial + 6), {}};
    assert(p->Complete()); return p;
}
int main() {
    Fixture f;
    std::vector<std::uint32_t> large(300);
    for (unsigned i = 0; i < large.size(); ++i) large[i] = i * 6197 + 0x07230203;
    f.modules[0].pCode = large.data(); f.modules[0].codeSize = large.size() * 4;
    const auto original = f.Key();
    Gen5GraphicsPipelineKey candidate;
    fail_new = true;
    assert(MakeGen5GraphicsPipelineKey(f.Input(), candidate, nullptr, true));
    assert(fail_new); fail_new = false;
    assert(candidate.words.empty() && candidate.lookup_hash == original.lookup_hash);
    Gen5GraphicsPipelineBundleCache cache;
    const auto pin = Pin(f, 100);
    assert(cache.Insert(original, pin));
    fail_new = true;
    assert(cache.FindFingerprintCompared(f.Input()) == pin);
    assert(fail_new); fail_new = false;
    // The changed word is deliberately absent from the sparse samples. A hash
    // collision must still fail the original complete shader comparison.
    large[1] ^= 0x100;
    Gen5GraphicsPipelineKey collision;
    assert(MakeGen5GraphicsPipelineKey(f.Input(), collision, nullptr, true));
    assert(collision.lookup_hash == original.lookup_hash);
    assert(!cache.FindFingerprintCompared(f.Input()));
    const auto changed = f.Key(); const auto changedPin = Pin(f, 200);
    assert(cache.Insert(changed, changedPin));
    assert(cache.FindFingerprintCompared(f.Input()) == changedPin);
    large[1] ^= 0x100;
    assert(cache.FindFingerprintCompared(f.Input()) == pin);
    auto optimizedInput = f.Input(); optimizedInput.optimized_artifacts = true;
    assert(!cache.FindFingerprintCompared(optimizedInput));
    auto optimizedKey = original;
    assert(SetGen5GraphicsPipelineArtifactPolicy(optimizedKey, true));
    Gen5GraphicsPipelineKey freshOptimized;
    assert(MakeGen5GraphicsPipelineKey(optimizedInput, freshOptimized));
    assert(freshOptimized == optimizedKey && freshOptimized.lookup_hash == optimizedKey.lookup_hash);
    const auto optimizedPin = Pin(f, 300);
    assert(cache.Insert(optimizedKey, optimizedPin));
    assert(cache.FindFingerprintCompared(optimizedInput) == optimizedPin);
    assert(cache.FindFingerprintCompared(f.Input()) == pin);
    auto wrong = f.Input(); ++wrong.device_generation;
    assert(!cache.FindFingerprintCompared(wrong));
    wrong = f.Input(); wrong.device = handle<VkDevice>(999);
    assert(!cache.FindFingerprintCompared(wrong));
    f.pipeline.pNext = &f.pipeline;
    assert(!cache.FindFingerprintCompared(f.Input()));
    f.pipeline.pNext = &f.rate;
    f.modules[0].codeSize = 1;
    assert(!cache.FindFingerprintCompared(f.Input()));
    f.modules[0].codeSize = large.size() * 4;
    for (unsigned i = 0; i < 256; ++i) {
        Fixture value;
        value.code[0][1] = i * 15439;
        value.raster.lineWidth = 1.f + float(i % 4);
        value.blend.blendConstants[2] = float(i) / 256.f;
        auto input = value.Input(); input.optimized_artifacts = (i & 1) != 0;
        Gen5GraphicsPipelineKey full, sparse;
        assert(MakeGen5GraphicsPipelineKey(input, full));
        fail_new = true;
        assert(MakeGen5GraphicsPipelineKey(input, sparse, nullptr, true));
        assert(fail_new); fail_new = false;
        assert(full.lookup_hash == sparse.lookup_hash && sparse.words.empty());
        Gen5GraphicsPipelineBundleCache bounded(Gen5GraphicsPipelineKeyBudget, 2);
        auto owned = Pin(value, 400 + i * 10);
        assert(bounded.Insert(full, owned));
        assert(bounded.FindFingerprintCompared(input) == owned);
        value.ds.depthCompareOp = VK_COMPARE_OP_GREATER;
        assert(!bounded.FindFingerprintCompared(input));
        bounded.Clear();
        assert(owned->Complete()); // Cache removal never authorizes draw retirement.
    }
    std::puts("PASS 256 complete-key roundtrips; no allocations on warm lookup; unsampled shader collision rejected; optimized policy, owner and unsupported-input guards");
}
''')


if __name__ == "__main__":
    unittest.main()
