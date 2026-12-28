"""Scene PSO working-set retention, without changing keys or in-flight ownership."""
import unittest
from tests import test_ps5_graphics_pipeline_bundle_cache_execution as original

class ScenePipelineWindow(unittest.TestCase):
    execute = original.GraphicsPipelineBundleCache.execute

    def test_scene_working_set_and_default_ceiling(self):
        self.execute(r'''
int main(){
 Fixture f;auto key=f.Key();
 auto pin=[](U id){return std::make_shared<Gen5GraphicsPipelineBundle>(Gen5GraphicsPipelineBundle{
  handle<VkDevice>(10),4,handle<VkPipeline>(id),handle<VkPipelineLayout>(id+1),
  {handle<VkDescriptorSetLayout>(id+2),handle<VkDescriptorSetLayout>(id+3)},
  handle<VkRenderPass>(id+4),{handle<VkShaderModule>(id+5),handle<VkShaderModule>(id+6),{}}});};
 Gen5GraphicsPipelineBundleCache old_cache;
 old_cache.SetEntryLimit(Gen5GraphicsPipelineSceneLimit);
 assert(old_cache.EntryLimit()==32);
 Gen5GraphicsPipelineBundleCache scene(Gen5GraphicsPipelineKeyBudget,32,Gen5GraphicsPipelineSceneLimit);
 scene.SetEntryLimit(Gen5GraphicsPipelineSceneLimit);
 std::vector<Gen5GraphicsPipelineKey> keys;
 for(U i=0;i<96;++i){auto k=key;k.words.push_back(uint32_t(i));k.hash=Gen5GraphicsPipelineKeyDetail::Hash(k.words);
  keys.push_back(k);assert(old_cache.Insert(k,pin(100+i*10)));assert(scene.Insert(k,pin(100+i*10)));}
 assert(old_cache.Count()==32&&scene.Count()==96);
 const auto before=scene.stats.hits;
 for(const auto& k:keys)assert(scene.Find(k));
 assert(scene.stats.hits-before==96);
 unsigned misses{};for(U i=0;i<keys.size();++i)if(!old_cache.Find(keys[i])){
  ++misses;assert(old_cache.Insert(keys[i],pin(2000+i*10)));}
 assert(misses==96);
 scene.SetEntryLimit(32);assert(scene.Count()==32);
 scene.SetEntryLimit(SIZE_MAX);assert(scene.EntryLimit()==128);
}
''')

    def test_scene_byte_budget_pins_failure_and_collision(self):
        self.execute(r'''
int main(){
 Fixture f;auto key=f.Key();unsigned destroyed{};
 auto make=[&](U id){Gen5GraphicsPipelineBundle raw{handle<VkDevice>(10),4,handle<VkPipeline>(id),
  handle<VkPipelineLayout>(id+1),{handle<VkDescriptorSetLayout>(id+2),handle<VkDescriptorSetLayout>(id+3)},
  handle<VkRenderPass>(id+4),{handle<VkShaderModule>(id+5),handle<VkShaderModule>(id+6),{}}};
  Gen5GraphicsPipelineBundlePin p;assert(OwnGen5GraphicsPipelineBundle(raw,[&](auto&)noexcept{++destroyed;},p));return p;};
 Gen5GraphicsPipelineBundleCache scene(key.Bytes()*2,32,128);scene.SetEntryLimit(128);
 auto held=make(100);assert(scene.Insert(key,held));
 auto collision=key;collision.words.back()^=1;assert(!scene.Find(collision));
 for(U i=0;i<16;++i){auto k=key;k.words.back()^=uint32_t(i+1);k.hash=Gen5GraphicsPipelineKeyDetail::Hash(k.words);
  assert(scene.Insert(k,make(200+i*10)));assert(scene.KeyBytes()<=key.Bytes()*2);assert(scene.Count()<=2);}
 assert(held->pipeline==handle<VkPipeline>(100));const auto count=scene.Count();
 auto k=key;k.words[1]^=1;k.hash=Gen5GraphicsPipelineKeyDetail::Hash(k.words);
 auto p=make(900);fail_new=true;assert(!scene.Insert(k,p));assert(scene.Count()==count);
 scene.SetEntryLimit(0);assert(!scene.Count());assert(held->pipeline==handle<VkPipeline>(100));
 auto before=destroyed;held.reset();assert(destroyed==before+1);
}
''')

if __name__ == '__main__':
    unittest.main()
