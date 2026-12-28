"""Execute complete Vulkan semantic keys and shared immutable bundle ownership."""
from pathlib import Path
import subprocess
import hashlib
import re
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]

PREAMBLE = r'''
#include <algorithm>
#include <cassert>
#include <cstdlib>
#include <cstring>
#include <limits>
#include <map>
#include <set>
#include <vector>
#include "gen5_graphics_pipeline_bundle_cache.h"
#include "gen5_joint_publication.h"
using namespace Lsx4::Ps5Desktop;
using U=std::uint64_t;
bool fail_new{};
void* operator new(std::size_t size){if(fail_new){fail_new=false;throw std::bad_alloc();}
 if(auto* p=std::malloc(size?size:1))return p;throw std::bad_alloc();}
void operator delete(void* p)noexcept{std::free(p);}
void operator delete(void* p,std::size_t)noexcept{std::free(p);}
template<class T>T handle(U value){return (T)(uintptr_t)value;}
struct Fixture {
 std::array<std::array<uint32_t,4>,3> code{{{{0x07230203,1,2,3}},{{0x07230203,4,5,6}},{{0x07230203,7,8,9}}}};
 std::array<VkShaderModuleCreateInfo,3> modules{};
 std::array<VkPipelineShaderStageCreateInfo,3> stages{};
 std::array<VkDescriptorSetLayoutBinding,2> bindings{};
 std::array<VkDescriptorSetLayoutCreateInfo,2> sets{};
 std::array<VkDescriptorSetLayout,2> set_handles{{handle<VkDescriptorSetLayout>(21),handle<VkDescriptorSetLayout>(22)}};
 VkPushConstantRange push{VK_SHADER_STAGE_VERTEX_BIT,4,16};
 VkPipelineLayoutCreateInfo layout{VK_STRUCTURE_TYPE_PIPELINE_LAYOUT_CREATE_INFO};
 std::array<VkAttachmentDescription,2> attachments{};
 std::array<VkAttachmentReference,2> inputs{{{0,VK_IMAGE_LAYOUT_GENERAL},{1,VK_IMAGE_LAYOUT_GENERAL}}};
 std::array<VkAttachmentReference,2> colors{{{0,VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL},{VK_ATTACHMENT_UNUSED,VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL}}};
 std::array<VkAttachmentReference,2> resolves{{{VK_ATTACHMENT_UNUSED,VK_IMAGE_LAYOUT_GENERAL},{VK_ATTACHMENT_UNUSED,VK_IMAGE_LAYOUT_GENERAL}}};
 VkAttachmentReference depth{1,VK_IMAGE_LAYOUT_DEPTH_STENCIL_ATTACHMENT_OPTIMAL};
 std::array<uint32_t,2> preserve{{0,1}};
 VkSubpassDescription subpass{};
 VkSubpassDependency dependency{VK_SUBPASS_EXTERNAL,0,VK_PIPELINE_STAGE_TRANSFER_BIT,VK_PIPELINE_STAGE_FRAGMENT_SHADER_BIT,VK_ACCESS_TRANSFER_WRITE_BIT,VK_ACCESS_SHADER_READ_BIT,VK_DEPENDENCY_BY_REGION_BIT};
 VkRenderPassCreateInfo pass{VK_STRUCTURE_TYPE_RENDER_PASS_CREATE_INFO};
 VkVertexInputBindingDescription vertex_binding{0,16,VK_VERTEX_INPUT_RATE_VERTEX};
 VkVertexInputAttributeDescription vertex_attribute{1,0,VK_FORMAT_R32G32_SFLOAT,4};
 VkPipelineVertexInputStateCreateInfo vertex{VK_STRUCTURE_TYPE_PIPELINE_VERTEX_INPUT_STATE_CREATE_INFO};
 VkPipelineInputAssemblyStateCreateInfo assembly{VK_STRUCTURE_TYPE_PIPELINE_INPUT_ASSEMBLY_STATE_CREATE_INFO,nullptr,0,VK_PRIMITIVE_TOPOLOGY_TRIANGLE_LIST,VK_FALSE};
 VkViewport viewport{0,1,960,540,0,1};VkRect2D scissor{{2,3},{960,540}};
 VkPipelineViewportStateCreateInfo views{VK_STRUCTURE_TYPE_PIPELINE_VIEWPORT_STATE_CREATE_INFO};
 VkPipelineRasterizationStateCreateInfo raster{VK_STRUCTURE_TYPE_PIPELINE_RASTERIZATION_STATE_CREATE_INFO,nullptr,0,VK_FALSE,VK_FALSE,VK_POLYGON_MODE_FILL,VK_CULL_MODE_NONE,VK_FRONT_FACE_COUNTER_CLOCKWISE,VK_FALSE,0,0,0,1};
 VkSampleMask mask=~0u;
 VkPipelineMultisampleStateCreateInfo sample{VK_STRUCTURE_TYPE_PIPELINE_MULTISAMPLE_STATE_CREATE_INFO,nullptr,0,VK_SAMPLE_COUNT_1_BIT,VK_FALSE,1,nullptr,VK_FALSE,VK_FALSE};
 VkPipelineDepthStencilStateCreateInfo ds{VK_STRUCTURE_TYPE_PIPELINE_DEPTH_STENCIL_STATE_CREATE_INFO,nullptr,0,VK_TRUE,VK_TRUE,VK_COMPARE_OP_LESS,VK_FALSE,VK_TRUE,{VK_STENCIL_OP_KEEP,VK_STENCIL_OP_REPLACE,VK_STENCIL_OP_ZERO,VK_COMPARE_OP_ALWAYS,0xff,0xf,4},{VK_STENCIL_OP_KEEP,VK_STENCIL_OP_ZERO,VK_STENCIL_OP_REPLACE,VK_COMPARE_OP_EQUAL,0xf,0xff,3},0,1};
 VkPipelineColorBlendAttachmentState color_blend{VK_TRUE,VK_BLEND_FACTOR_SRC_ALPHA,VK_BLEND_FACTOR_ONE_MINUS_SRC_ALPHA,VK_BLEND_OP_ADD,VK_BLEND_FACTOR_ONE,VK_BLEND_FACTOR_ZERO,VK_BLEND_OP_ADD,15};
 VkPipelineColorBlendStateCreateInfo blend{VK_STRUCTURE_TYPE_PIPELINE_COLOR_BLEND_STATE_CREATE_INFO};
 VkPipelineFragmentShadingRateStateCreateInfoKHR rate{VK_STRUCTURE_TYPE_PIPELINE_FRAGMENT_SHADING_RATE_STATE_CREATE_INFO_KHR,nullptr,{2,2},{VK_FRAGMENT_SHADING_RATE_COMBINER_OP_KEEP_KHR,VK_FRAGMENT_SHADING_RATE_COMBINER_OP_KEEP_KHR}};
 VkGraphicsPipelineCreateInfo pipeline{VK_STRUCTURE_TYPE_GRAPHICS_PIPELINE_CREATE_INFO};
 VkDevice device=handle<VkDevice>(10);U generation=4;bool capture{},instrumentation{};
 Fixture(){
  for(unsigned i=0;i<3;++i){modules[i]={VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO};stages[i]={VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_CREATE_INFO};
   stages[i].stage=i==0?VK_SHADER_STAGE_VERTEX_BIT:i==1?VK_SHADER_STAGE_FRAGMENT_BIT:VK_SHADER_STAGE_GEOMETRY_BIT;stages[i].module=handle<VkShaderModule>(30+i);stages[i].pName="main";}
  bindings[0]={3,VK_DESCRIPTOR_TYPE_STORAGE_BUFFER,1,VK_SHADER_STAGE_VERTEX_BIT,nullptr};
  bindings[1]={7,VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE,2,VK_SHADER_STAGE_FRAGMENT_BIT,nullptr};
  for(auto& s:sets)s={VK_STRUCTURE_TYPE_DESCRIPTOR_SET_LAYOUT_CREATE_INFO};
  for(auto& a:attachments)a={0,VK_FORMAT_R8G8B8A8_UNORM,VK_SAMPLE_COUNT_1_BIT,VK_ATTACHMENT_LOAD_OP_LOAD,VK_ATTACHMENT_STORE_OP_STORE,VK_ATTACHMENT_LOAD_OP_DONT_CARE,VK_ATTACHMENT_STORE_OP_DONT_CARE,VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL,VK_IMAGE_LAYOUT_COLOR_ATTACHMENT_OPTIMAL};
  subpass.pipelineBindPoint=VK_PIPELINE_BIND_POINT_GRAPHICS;subpass.inputAttachmentCount=1;subpass.colorAttachmentCount=1;subpass.preserveAttachmentCount=1;
  blend.blendConstants[0]=0.5f;blend.blendConstants[1]=-0.0f;blend.blendConstants[2]=1;blend.blendConstants[3]=2;
  pipeline.stageCount=3;pipeline.basePipelineIndex=-1;Rebind();
 }
 void Rebind(){
  for(unsigned i=0;i<3;++i){modules[i].pCode=code[i].data();modules[i].codeSize=code[i].size()*4;sets[i%2].pBindings=&bindings[i%2];sets[i%2].bindingCount=1;}
  layout.setLayoutCount=2;layout.pSetLayouts=set_handles.data();layout.pushConstantRangeCount=1;layout.pPushConstantRanges=&push;
  subpass.pInputAttachments=inputs.data();subpass.pColorAttachments=colors.data();subpass.pResolveAttachments=resolves.data();subpass.pDepthStencilAttachment=&depth;subpass.pPreserveAttachments=preserve.data();
  pass.attachmentCount=2;pass.pAttachments=attachments.data();pass.subpassCount=1;pass.pSubpasses=&subpass;pass.dependencyCount=1;pass.pDependencies=&dependency;
  vertex.vertexBindingDescriptionCount=1;vertex.pVertexBindingDescriptions=&vertex_binding;vertex.vertexAttributeDescriptionCount=1;vertex.pVertexAttributeDescriptions=&vertex_attribute;
  views.viewportCount=1;views.pViewports=&viewport;views.scissorCount=1;views.pScissors=&scissor;
  sample.pSampleMask=&mask;blend.attachmentCount=1;blend.pAttachments=&color_blend;
  pipeline.pNext=&rate;pipeline.pStages=stages.data();pipeline.pVertexInputState=&vertex;pipeline.pInputAssemblyState=&assembly;pipeline.pViewportState=&views;
  pipeline.pRasterizationState=&raster;pipeline.pMultisampleState=&sample;pipeline.pDepthStencilState=&ds;pipeline.pColorBlendState=&blend;
  pipeline.layout=handle<VkPipelineLayout>(40);pipeline.renderPass=handle<VkRenderPass>(41);
 }
 Gen5GraphicsPipelineKeyInput Input()const{return {device,generation,&pipeline,{modules.data(),pipeline.stageCount},sets,&layout,&pass,capture,instrumentation};}
 Gen5GraphicsPipelineKey Key()const{Gen5GraphicsPipelineKey k;assert(MakeGen5GraphicsPipelineKey(Input(),k));return k;}
};
'''


class GraphicsPipelineBundleCache(unittest.TestCase):
    def execute(self, body, preamble=PREAMBLE):
        compiler, env, msvc = support.compiler_command()
        roots = (ROOT / 'src/executor/ps5_desktop', ROOT / 'externals/vulkan-headers/include')
        include = ['/I' + str(p) for p in roots] if msvc else [x for p in roots for x in ('-I', str(p))]
        with tempfile.TemporaryDirectory(prefix='lsx4-graphics-pso-') as directory:
            cpp, exe = Path(directory) / 'test.cpp', Path(directory) / 'test.exe'
            cpp.write_text(preamble + body)
            args = [str(cpp), f'/Fe:{exe}'] if msvc else [str(cpp), '-o', str(exe)]
            result = subprocess.run(compiler + include + args, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(exe)], cwd=directory, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_every_semantic_field_exact_code_padding_handles_and_failure(self):

        fields = {
            'pipeline': ['subpass'], 'layout': ['flags', 'pushConstantRangeCount'],
            'pass': ['flags', 'attachmentCount', 'dependencyCount'],
            'vertex': ['flags', 'vertexBindingDescriptionCount', 'vertexAttributeDescriptionCount'],
            'vertex_binding': ['binding', 'stride', 'inputRate'],
            'vertex_attribute': ['location', 'binding', 'format', 'offset'],
            'assembly': ['flags', 'topology', 'primitiveRestartEnable'],
            'views': ['flags', 'viewportCount', 'scissorCount'],
            'raster': ['flags', 'depthClampEnable', 'rasterizerDiscardEnable', 'polygonMode', 'cullMode', 'frontFace', 'depthBiasEnable'],
            'sample': ['flags', 'rasterizationSamples', 'sampleShadingEnable', 'alphaToCoverageEnable', 'alphaToOneEnable'],
            'ds': ['flags', 'depthTestEnable', 'depthWriteEnable', 'depthCompareOp', 'depthBoundsTestEnable', 'stencilTestEnable'],
            'blend': ['flags', 'logicOpEnable', 'logicOp', 'attachmentCount'],
            'color_blend': ['blendEnable', 'srcColorBlendFactor', 'dstColorBlendFactor', 'colorBlendOp', 'srcAlphaBlendFactor', 'dstAlphaBlendFactor', 'alphaBlendOp', 'colorWriteMask'],
            'subpass': ['flags', 'pipelineBindPoint', 'inputAttachmentCount', 'colorAttachmentCount', 'preserveAttachmentCount'],
            'dependency': ['srcSubpass', 'dstSubpass', 'srcStageMask', 'dstStageMask', 'srcAccessMask', 'dstAccessMask', 'dependencyFlags'],
            'push': ['stageFlags', 'offset', 'size'], 'depth': ['attachment', 'layout'],
        }
        for prefix in ('stages[0]', 'stages[1]', 'stages[2]'):
            fields[prefix] = ['flags', 'stage']
        for prefix in ('modules[0]', 'modules[1]', 'modules[2]'):
            fields[prefix] = ['flags']
        for prefix in ('sets[0]', 'sets[1]'):
            fields[prefix] = ['flags', 'bindingCount']
        for prefix in ('bindings[0]', 'bindings[1]'):
            fields[prefix] = ['binding', 'descriptorType', 'descriptorCount', 'stageFlags']
        for prefix in ('attachments[0]', 'attachments[1]'):
            fields[prefix] = ['flags', 'format', 'samples', 'loadOp', 'storeOp', 'stencilLoadOp', 'stencilStoreOp', 'initialLayout', 'finalLayout']
        for prefix in ('inputs[0]', 'colors[0]', 'resolves[0]'):
            fields[prefix] = ['attachment', 'layout']
        for prefix in ('ds.front', 'ds.back'):
            fields[prefix] = ['failOp', 'passOp', 'depthFailOp', 'compareOp', 'compareMask', 'writeMask', 'reference']
        mutations = []
        for prefix, names in fields.items():
            for field in names:
                path = f'f.{prefix}.{field}'
                mutations.append(f'mutate([](Fixture& f){{{path}=static_cast<decltype({path})>(uint32_t({path})^1u);}});')
        for path in ('viewport.x', 'viewport.y', 'viewport.width', 'viewport.height', 'viewport.minDepth', 'viewport.maxDepth',
                     'raster.depthBiasConstantFactor', 'raster.depthBiasClamp', 'raster.depthBiasSlopeFactor', 'raster.lineWidth',
                     'sample.minSampleShading', 'ds.minDepthBounds', 'ds.maxDepthBounds',
                     *(f'blend.blendConstants[{i}]' for i in range(4))):
            mutations.append(f'mutate([](Fixture& f){{f.{path}=std::bit_cast<float>(std::bit_cast<uint32_t>(f.{path})^1u);}});')
        for path in ('scissor.offset.x', 'scissor.offset.y', 'scissor.extent.width', 'scissor.extent.height',
                     'rate.fragmentSize.width', 'rate.fragmentSize.height', 'rate.combinerOps[0]', 'rate.combinerOps[1]'):
            mutations.append(f'mutate([](Fixture& f){{f.{path}=static_cast<std::remove_reference_t<decltype(f.{path})>>(uint32_t(f.{path})^1u);}});')
        self.execute(r'''
int main(){
 Fixture original;const auto key=original.Key();unsigned changed{};
 auto mutate=[&](auto change){Fixture f=original;f.Rebind();change(f);Gen5GraphicsPipelineKey result;
   assert(!MakeGen5GraphicsPipelineKey(f.Input(),result)||!(result==key));
   assert(!MatchesGen5GraphicsPipelineKey(f.Input(),key));++changed;};
MUTATIONS
 for(unsigned stage=0;stage<3;++stage)for(unsigned word=0;word<4;++word)
   mutate([&](Fixture& f){f.code[stage][word]^=0x80000001u;});
 mutate([](Fixture& f){f.device=handle<VkDevice>(11);});mutate([](Fixture& f){++f.generation;});
 mutate([](Fixture& f){f.preserve[0]^=1;});mutate([](Fixture& f){f.mask^=1;});
 mutate([](Fixture& f){f.pipeline.pNext=nullptr;});mutate([](Fixture& f){f.pipeline.pDepthStencilState=nullptr;});
 mutate([](Fixture& f){f.sample.pSampleMask=nullptr;});mutate([](Fixture& f){f.subpass.pResolveAttachments=nullptr;});
 mutate([](Fixture& f){f.subpass.pDepthStencilAttachment=nullptr;});mutate([](Fixture& f){f.pipeline.stageCount=2;});
 auto optimized_input=original.Input();optimized_input.optimized_artifacts=true;
 Gen5GraphicsPipelineKey optimized_key;
 assert(MakeGen5GraphicsPipelineKey(optimized_input,optimized_key)&&!(optimized_key==key));
 auto transitioned=key;assert(SetGen5GraphicsPipelineArtifactPolicy(transitioned,true));
 assert(transitioned==optimized_key);assert(SetGen5GraphicsPipelineArtifactPolicy(transitioned,false));
 assert(transitioned==key);auto malformed=key;malformed.words[0]=2;
 assert(!SetGen5GraphicsPipelineArtifactPolicy(malformed,true));
 assert(changed>150);
 Fixture same=original;same.Rebind();
 // Different addresses/ephemeral handles and Vulkan padding are NOT a key.
 for(auto& s:same.stages)s.module=handle<VkShaderModule>(1000);
 same.pipeline.layout=handle<VkPipelineLayout>(2000);same.pipeline.renderPass=handle<VkRenderPass>(3000);
 same.set_handles={handle<VkDescriptorSetLayout>(4000),handle<VkDescriptorSetLayout>(5000)};
 auto poison=[](auto& v){using T=std::decay_t<decltype(v)>;const auto begin=offsetof(T,sType)+sizeof(v.sType),end=offsetof(T,pNext);
   if(end>begin)std::memset(reinterpret_cast<uint8_t*>(&v)+begin,0x7b,end-begin);};
 poison(same.pipeline);poison(same.layout);poison(same.pass);for(auto& s:same.stages)poison(s);
 assert(same.Key()==key);
 // Compare float BITS, including signed zero and identical/different NaNs.
 Fixture nan=original;nan.Rebind();nan.blend.blendConstants[0]=std::bit_cast<float>(0x7fc00123u);
 auto n1=nan.Key(),n2=nan.Key();assert(n1==n2);nan.blend.blendConstants[0]=std::bit_cast<float>(0x7fc00124u);assert(!(nan.Key()==n1));
 Fixture zero=original;zero.Rebind();zero.blend.blendConstants[1]=0.0f;assert(!(zero.Key()==key));
 // Unsupported/new chains and specialization are fail-closed, not dropped draws.
 VkBaseInStructure unknown{VK_STRUCTURE_TYPE_APPLICATION_INFO,nullptr};VkSpecializationInfo specialization{};
 VkPipelineDynamicStateCreateInfo dynamic{VK_STRUCTURE_TYPE_PIPELINE_DYNAMIC_STATE_CREATE_INFO};
 mutate([&](Fixture& f){f.pipeline.pNext=&unknown;});mutate([&](Fixture& f){f.rate.pNext=&unknown;});
 for(unsigned i=0;i<3;++i){mutate([&](Fixture& f){f.stages[i].pNext=&unknown;});
   mutate([&](Fixture& f){f.stages[i].pSpecializationInfo=&specialization;});mutate([&](Fixture& f){f.modules[i].pNext=&unknown;});}
 mutate([&](Fixture& f){f.pipeline.pDynamicState=&dynamic;});
 mutate([](Fixture& f){f.capture=true;});mutate([](Fixture& f){f.instrumentation=true;});
 mutate([](Fixture& f){f.stages[0].pName="not-main";});
 mutate([](Fixture& f){f.modules[0].codeSize=3;});
 mutate([](Fixture& f){f.modules[0].codeSize=Gen5GraphicsPipelineMaxKeyBytes+4;f.modules[0].pCode=(uint32_t*)1;});
 mutate([](Fixture& f){f.sets[0].bindingCount=UINT32_MAX;f.sets[0].pBindings=(VkDescriptorSetLayoutBinding*)1;});
 Gen5GraphicsPipelineKey intact=key;fail_new=true;assert(!MakeGen5GraphicsPipelineKey(original.Input(),intact));assert(!fail_new&&intact==key);
 // Hash collision never becomes equality authority.
 auto collision=key;collision.words.back()^=1;collision.hash=key.hash;assert(!(collision==key));
}
'''.replace('MUTATIONS', '\n'.join(mutations)))

    def test_live_immutable_module_receipts_keep_full_state_and_byte_fallback(self):
        self.execute(r'''
int main(){
 Fixture f;
 std::array<std::shared_ptr<const std::vector<uint32_t>>,3> owners;
 for(unsigned i=0;i<3;++i){
   owners[i]=std::make_shared<const std::vector<uint32_t>>(f.code[i].begin(),f.code[i].end());
   f.modules[i].pCode=owners[i]->data();f.modules[i].codeSize=owners[i]->size()*4;
 }
 auto input=f.Input();input.module_owners=owners;
 Gen5GraphicsPipelineKey key;assert(MakeGen5GraphicsPipelineKey(input,key));
 using namespace Gen5GraphicsPipelineKeyDetail;
 for(unsigned i=0;i<3;++i){assert(SameLiveModule(f.modules[i],owners[i],key.module_owners[i]));
   assert(owners[i].use_count()==1);}
 assert(MatchesGen5GraphicsPipelineKey(input,key));
 // Receipts are not a replacement for ANY device, policy or fixed-state check.
 input.device_generation++;assert(!MatchesGen5GraphicsPipelineKey(input,key));input.device_generation--;
 input.device=handle<VkDevice>(999);assert(!MatchesGen5GraphicsPipelineKey(input,key));input.device=f.device;
 input.optimized_artifacts=true;assert(!MatchesGen5GraphicsPipelineKey(input,key));input.optimized_artifacts=false;
 f.color_blend.dstColorBlendFactor=VK_BLEND_FACTOR_ZERO;
 assert(!MatchesGen5GraphicsPipelineKey(input,key));f.color_blend.dstColorBlendFactor=VK_BLEND_FACTOR_ONE_MINUS_SRC_ALPHA;
 input.capture=true;assert(!MatchesGen5GraphicsPipelineKey(input,key));input.capture=false;
 // Equal address with a different ownership control block is NOT a proof.
 const auto original=owners[0];
 owners[0]=std::shared_ptr<const std::vector<uint32_t>>(original.get(),[](const auto*){});
 assert(!SameLiveModule(f.modules[0],owners[0],key.module_owners[0]));
 assert(MatchesGen5GraphicsPipelineKey(input,key));owners[0]=original;
 // Actual lowered/bridged code must match the canonical bytes even if an
 // unrelated immutable module owner was offered alongside it.
 f.modules[1].pCode=f.code[1].data();
 assert(!SameLiveModule(f.modules[1],owners[1],key.module_owners[1]));
 assert(MatchesGen5GraphicsPipelineKey(input,key));
 f.code[1][2]^=1;assert(!MatchesGen5GraphicsPipelineKey(input,key));f.code[1][2]^=1;
 f.modules[1].pCode=owners[1]->data();
 // No receipt means original byte equality, never a sparse-hash acceptance.
 input.module_owners={};assert(MatchesGen5GraphicsPipelineKey(input,key));
 f.modules[2].pCode=f.code[2].data();f.code[2][3]^=1;
 assert(!MatchesGen5GraphicsPipelineKey(input,key));f.code[2][3]^=1;
 // Canonical key/hash remain identical without the acceleration metadata.
 Gen5GraphicsPipelineKey plain;assert(MakeGen5GraphicsPipelineKey(input,plain));
 assert(plain==key&&plain.lookup_hash==key.lookup_hash);
 // Weak receipts must neither retain evicted compiler payloads nor accept a
 // replacement generation. Equal replacement bytes still use full comparison.
 auto expired=key.module_owners[2];owners[2].reset();assert(expired.expired());
 owners[2]=std::make_shared<const std::vector<uint32_t>>(f.code[2].begin(),f.code[2].end());
 f.modules[2].pCode=owners[2]->data();input.module_owners=owners;
 assert(!SameLiveModule(f.modules[2],owners[2],expired));
 assert(MatchesGen5GraphicsPipelineKey(input,key));
 RememberValidatedModules(input,key);
 assert(SameLiveModule(f.modules[2],owners[2],key.module_owners[2]));
 // Actual cache paths exercise receipt refresh only after full state match.
 unsigned destroyed{};Gen5GraphicsPipelineBundle raw{f.device,f.generation,
   handle<VkPipeline>(101),handle<VkPipelineLayout>(102),
   {handle<VkDescriptorSetLayout>(103),handle<VkDescriptorSetLayout>(104)},handle<VkRenderPass>(105),
   {handle<VkShaderModule>(106),handle<VkShaderModule>(107),handle<VkShaderModule>(108)}};
 Gen5GraphicsPipelineBundlePin pin;
 assert(OwnGen5GraphicsPipelineBundle(raw,[&](auto&)noexcept{++destroyed;},pin));
 Gen5GraphicsPipelineBundleCache cache;assert(cache.Insert(key,pin));
 assert(cache.FindFingerprintCompared(input)==pin);
 f.blend.logicOpEnable=VK_TRUE;assert(!cache.FindFingerprintCompared(input));f.blend.logicOpEnable=VK_FALSE;
 assert(cache.FindRecentCompared(input)==pin);
 cache.Clear();pin.reset();assert(destroyed==1);
}
''')

    def test_ps4_entire_presenter_preprocessor_equivalence_and_actual_reset(self):
        archive = Path('F:/lsx4-astro-diagnostics-20261010/sons-joint-scan-r8-built-source-20261017/vulkan_presenter.cpp')
        self.assertEqual(hashlib.sha256(archive.read_bytes()).hexdigest(),
                         'cf5b7ab977288c08108a8ca5a26ec33c07f1049aa88afb23e603470d3c018f35')
        source = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'
        compiler, env, msvc = support.compiler_command()
        results = []
        with tempfile.TemporaryDirectory(prefix='lsx4-bundle-ps4-preprocess-') as directory:
            cpp = Path(directory) / 'compare.cpp'
            for path in (archive, source):
                text = re.sub(r'^\s*#include[^\n]*', '', path.read_text(), flags=re.M)
                text = text.replace('__LINE__', 'TEST_SOURCE_LINE')
                cpp.write_text('#define __ANDROID__ 1\n' + text)
                args = ['/EP', str(cpp)] if msvc else ['-E', '-P', str(cpp)]
                result = subprocess.run(compiler + args, cwd=directory, env=env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                results.append(re.findall(r'\w+|[^\s]', result.stdout))
        self.assertEqual(results[0], results[1], 'PS4 preprocessed presenter changed')
        text = source.read_text()
        fields = text[text.index('    bool graphics_pipeline_bundle_diagnostic{};'):
                      text.index('#endif', text.index('    bool graphics_pipeline_bundle_diagnostic{};'))]
        reset = support.block(text, 'void DestroyPresenter(')
        self.assertIn('presenter = {};', reset)



        shared_start = text.index('// Every immutable owner keeps the actual device and dispatch VALUES.')
        shared_end = text.index('#endif', shared_start)
        shared_types = ('#define LSX4_PS5_DESKTOP_PATH 1\n'
                        '#include "gen5_shared_sampled_cache.h"\n'
                        '#include "gen5_cpu_linear_upload_cache.h"\n'
                        '#include "gen5_immutable_buffer_cache.h"\n'
                        '#include "gen5_cpu_linear_allocation_pool.h"\n'
                        '#include "gen5_image_upload_cache.h"\n'
                        '#include "gen5_immutable_zero_upload.h"\n'
                        '#include "gen5_early_draw_submission.h"\n'
                        '#include "gen5_snapshot_scratch.h"\n' +
                        support.block(text, 'struct Gen5ReusableHostBuffer {') + ';\n' +
                        support.block(text, 'struct Gen5RetainedImage {') + ';\n' +
                        'using Gen5RetainedImageKey = std::array<std::uint64_t, 24>;\n' +
                        text[shared_start:shared_end])
        self.execute(shared_types + '\nstruct P{\n' + fields + '\n};int main(){P presenter;presenter={};}')

    def test_actual_strict_title_selector_and_park_drops_lookup_owner_only(self):
        runtime = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        parser = support.block(runtime, 'bool Ps5MarkerAppliesToTitle(').replace(
            'std::fopen(path, "rb")', 'OpenMarker(path)')
        gate = support.block(runtime, 'bool Ps5TitleScopedDiagnosticEnabled(')
        presenter = (ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        start = presenter.index('    const bool explicit_pipeline_bundle =')
        selection = presenter[start:presenter.index('    presenter.graphics_readonly_buffers_diagnostic', start)]
        clear_start = presenter.index('    if (!presenter.graphics_pipeline_bundle_diagnostic)', start)
        selection += presenter[clear_start:presenter.index('#endif',clear_start)]
        self.execute(r'''
#include <atomic>
#include <cstdio>
#include <string>
#include <string_view>
std::atomic<bool> g_ps5_marker_title_ready{false};std::string g_ps5_marker_title="PPSA28997",content;
std::string g_pipeline_cache_title="PPSA28997";
bool exists=false;
bool g_driver_optimization_enabled=false,g_async_pipeline_enabled=false;
FILE* OpenMarker(const char* path){assert(std::string(path)=="/data/user/0/app.lsx4.android/files/lsx4-home/diag-ps5-graphics-pipeline-bundle-scoped");
 if(!exists)return nullptr;FILE* f=std::tmpfile();assert(f);assert(std::fwrite(content.data(),1,content.size(),f)==content.size());std::rewind(f);return f;}
PARSER
namespace Lsx4::Ps5Desktop {
GATE
}
struct Presenter {bool graphics_pipeline_bundle_diagnostic{},draw_resource_recycling{};
 bool geometry_program_reuse{};struct {void Clear(){}} geometry_programs;
 Gen5GraphicsPipelineBundleCache graphics_pipeline_bundles{Gen5GraphicsPipelineKeyBudget,32,Gen5GraphicsPipelineSceneLimit};};
void refresh(Presenter& presenter){
SELECTION
}
int main(){Presenter p;refresh(p);assert(!p.graphics_pipeline_bundle_diagnostic);
 g_ps5_marker_title_ready=true;refresh(p);assert(!p.graphics_pipeline_bundle_diagnostic);
 exists=true;
 for(auto text:{""," \t\r\n,;","PPSA289970","PPSA02929"}){content=text;refresh(p);assert(!p.graphics_pipeline_bundle_diagnostic);}
 content="PPSA28997";refresh(p);assert(p.graphics_pipeline_bundle_diagnostic);
 assert(p.graphics_pipeline_bundles.EntryLimit()==128);
 g_pipeline_cache_title="PPSA02929";g_ps5_marker_title="PPSA02929";content="PPSA02929";
 refresh(p);assert(p.graphics_pipeline_bundle_diagnostic&&p.graphics_pipeline_bundles.EntryLimit()==32);
 g_pipeline_cache_title="PPSA28997";g_ps5_marker_title="PPSA28997";content="PPSA28997";
 refresh(p);assert(p.graphics_pipeline_bundles.EntryLimit()==128);
 Fixture f;auto key=f.Key();unsigned destroyed{};
 Gen5GraphicsPipelineBundle raw{handle<VkDevice>(10),4,handle<VkPipeline>(1),handle<VkPipelineLayout>(2),
   {handle<VkDescriptorSetLayout>(3),handle<VkDescriptorSetLayout>(4)},handle<VkRenderPass>(5),{handle<VkShaderModule>(6),handle<VkShaderModule>(7),{}}};
 Gen5GraphicsPipelineBundlePin queued;assert(OwnGen5GraphicsPipelineBundle(raw,[&](auto& b)noexcept{++destroyed;b={};},queued));
 assert(p.graphics_pipeline_bundles.Insert(key,queued));content="";refresh(p);
 assert(!p.graphics_pipeline_bundle_diagnostic&&p.graphics_pipeline_bundles.Count()==0&&!destroyed&&queued);
 queued.reset();assert(destroyed==1);
}
'''.replace('PARSER', parser).replace('GATE', gate).replace('SELECTION', selection))

    def test_shared_ownership_cache_eviction_failures_and_real_joint_policy(self):
        self.execute(r'''
std::set<U> alive,busy;unsigned created{},destroyed{},fresh_descriptors{},fresh_framebuffers{};
Gen5GraphicsPipelineBundle raw_bundle(U id){return {handle<VkDevice>(10),4,handle<VkPipeline>(id),handle<VkPipelineLayout>(id+1000),
 {handle<VkDescriptorSetLayout>(id+2000),handle<VkDescriptorSetLayout>(id+3000)},handle<VkRenderPass>(id+4000),
 {handle<VkShaderModule>(id+5000),handle<VkShaderModule>(id+6000),handle<VkShaderModule>(id+7000)}};}
auto destroy=[](Gen5GraphicsPipelineBundle& b)noexcept{
 U id=(U)(uintptr_t)b.pipeline;assert(!busy.contains(id));assert(alive.erase(id)==1);++destroyed;b={};};
Gen5GraphicsPipelineBundlePin create(){const U id=++created;alive.insert(id);auto raw=raw_bundle(id);Gen5GraphicsPipelineBundlePin pin;
 assert(OwnGen5GraphicsPipelineBundle(raw,destroy,pin));assert(!raw.pipeline&&pin->Complete());return pin;}
int main(){
 Fixture f;const auto key=f.Key();Gen5GraphicsPipelineBundleCache cache;
 // Actual production cache/helper execution under ON/OFF creation doubles.
 for(bool on:{false,true}){cache.Clear();const auto before=created;
   for(unsigned draw=0;draw<32;++draw){auto pin=on?cache.Find(key):Gen5GraphicsPipelineBundlePin{};
     if(!pin){pin=create();if(on)assert(cache.Insert(key,pin));}
     ++fresh_descriptors;++fresh_framebuffers; // NEVER stored in immutable bundle.
   }assert(created-before==(on?1u:32u));cache.Clear();}
 assert(fresh_descriptors==64&&fresh_framebuffers==64&&alive.empty());
 // Failed host owner allocation does not adopt/free the caller's raw handles.
 U id=++created;alive.insert(id);auto raw=raw_bundle(id);Gen5GraphicsPipelineBundlePin missing;
 fail_new=true;assert(!OwnGen5GraphicsPipelineBundle(raw,destroy,missing));assert(!fail_new&&raw.pipeline&&!missing&&alive.contains(id));destroy(raw);
 auto pin=create();fail_new=true;assert(!cache.Insert(key,pin));assert(!fail_new&&pin&&cache.Count()==0);pin.reset();
 // Device and generation identity are mandatory; every rejected insertion
 // leaves the original caller owning its bundle.
 pin=create();auto wrong=key;wrong.device_generation++;assert(!cache.Insert(wrong,pin));
 wrong=key;wrong.device=handle<VkDevice>(11);assert(!cache.Insert(wrong,pin));
 Gen5GraphicsPipelineBundleCache tiny(1,1);assert(!tiny.Insert(key,pin));pin.reset();
 // Simulate every partially-created Vulkan bundle failure, using the old
 // caller destruction fallback; incomplete handles never enter shared owners.
 for(unsigned failure=0;failure<7;++failure){id=++created;alive.insert(id);raw=raw_bundle(id);
   if(failure==0)raw.device={};if(failure==1)raw.device_generation=0;if(failure==2)raw.pipeline_layout={};
   if(failure==3)raw.set_layouts[0]={};if(failure==4)raw.set_layouts[1]={};if(failure==5)raw.render_pass={};if(failure==6)raw.modules[0]={};
   assert(!OwnGen5GraphicsPipelineBundle(raw,destroy,missing));assert(!missing);destroy(raw);}
 // Sixteen queued draw owners pin immutable PSOs while a bounded lookup LRU
 // evicts them. They are NOT evicted into an unbounded retired-resource list.
 for(auto completion:{Gen5JointPublicationCompletion::Rejected,Gen5JointPublicationCompletion::Retired,
      Gen5JointPublicationCompletion::RetiredError,Gen5JointPublicationCompletion::DeviceLost}){
   Gen5GraphicsPipelineBundleCache small(Gen5GraphicsPipelineKeyBudget,2);
   std::vector<Gen5GraphicsPipelineBundlePin> queued;std::array<U,16> commands{};
   for(unsigned i=0;i<16;++i){auto unique=key;unique.words.back()=i;unique.hash=Gen5GraphicsPipelineKeyDetail::Hash(unique.words);
     auto owner=create();commands[i]=i+1;busy.insert((U)(uintptr_t)owner->pipeline);queued.push_back(owner);assert(small.Insert(unique,owner));}
   assert(small.Count()==2&&queued.size()==16);small.Clear();assert(small.KeyBytes()==0);
   const auto plan=Gen5JointPublicationPlan<U,U>::Build(true,true,commands,128,99,100);assert(plan.Ready());
   bool released{};
   auto release=[&](bool){released=true;for(auto& p:queued)busy.erase((U)(uintptr_t)p->pipeline);queued.clear();};
   auto pending=Gen5SubmitJointPublication(plan,[]{assert(false);return false;},[]{assert(false);return Gen5JointPublicationCompletion::Rejected;},
     [](auto,U){return Gen5JointPublicationCompletion::Pending;},release);
   assert(!pending.CanReleasePublication()&&!released&&queued.size()==16);
   auto done=Gen5SubmitJointPublication(plan,[]{assert(false);return false;},[]{assert(false);return Gen5JointPublicationCompletion::Rejected;},
     [&](auto submitted,U fence){assert(submitted.size()==17&&submitted.back()==99&&fence==100);return completion;},release);
   assert(done.CanReleasePublication()&&released&&queued.empty()&&busy.empty());
 }
 assert(alive.empty()&&created==destroyed);
 // Hard entry and host-payload caps remain bounded even if configuration asks
 // for more. Cache clearing drops only cache pins, not the active draw owner.
 Gen5GraphicsPipelineBundleCache bounded(SIZE_MAX,SIZE_MAX);std::vector<Gen5GraphicsPipelineBundlePin> active;
 for(unsigned i=0;i<80;++i){auto k=key;k.words.back()=i;k.hash=Gen5GraphicsPipelineKeyDetail::Hash(k.words);auto p=create();assert(bounded.Insert(k,p));
   assert(bounded.Count()<=32&&bounded.KeyBytes()<=Gen5GraphicsPipelineKeyBudget);if(i==79)active.push_back(p);}
 bounded.Clear();assert(alive.size()==1);active.clear();assert(alive.empty()&&created==destroyed);
}
''')

    def test_actual_queued_transfer_clear_joint_and_predevice_teardown(self):
        text = (ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        gfx = support.block(text, 'bool ExecuteVulkanGen5Graphics(')
        start = gfx.index('        owned.descriptor_pools =')
        end = gfx.index('        result = SubmitGen5DeferredDraw(', start)
        transfer = gfx[start:end]
        clear = support.block(text, 'void ClearGen5DeferredDrawsAfterRetirement(Presenter& presenter) {')
        start = clear.index('    for (auto& draw : presenter.deferred_draws) {')
        end = clear.index('        for (auto sampler : draw.samplers)', start)
        clear = clear[start:end] + '\n}\n' + clear[clear.index('    presenter.deferred_draws.clear();'):]
        destroy = support.block(text, 'void DestroyPresenter(')
        prefix = destroy[destroy.index('    StopAsyncPipelineState('):destroy.index('    DestroyGen5ComputePipelineCache(')]
        self.assertLess(destroy.index('graphics_pipeline_bundles.Clear()'), destroy.index('vkDestroyDevice('))
        self.assertLess(destroy.index('ClearGen5DeferredDrawsAfterRetirement('), destroy.index('graphics_pipeline_bundles.Clear()'))


        self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#include "gen5_retired_command_cache.h"
#include "gen5_retired_descriptor_cache.h"
#include "gen5_early_draw_submission.h"
#include <string>
using Commands=Gen5RetiredCommandCache<VkDevice,VkCommandPool,VkCommandBuffer,VkFence>;
using Gen5RetiredDescriptors=Gen5RetiredDescriptorCache<VkDevice,VkDescriptorPool>;
bool device_alive=true;unsigned idle_calls{},idle_failures{},bundle_deaths{},next_id=1;
std::set<U> alive_pipelines,busy_pipelines,pending_commands,invalid_commands;
std::vector<std::string> events;
U number(auto h){return (U)(uintptr_t)h;}
VKAPI_ATTR void VKAPI_CALL vkFreeCommandBuffers(VkDevice,VkCommandPool,unsigned count,const VkCommandBuffer* cb){
 assert(device_alive&&count==1&&!pending_commands.contains(number(*cb)));events.push_back("command");}
VKAPI_ATTR void VKAPI_CALL vkDestroyFence(VkDevice,VkFence,const VkAllocationCallbacks*){assert(device_alive);events.push_back("fence");}
VKAPI_ATTR void VKAPI_CALL vkDestroyDescriptorPool(VkDevice,VkDescriptorPool,const VkAllocationCallbacks*){assert(device_alive);events.push_back("descriptors");}
VKAPI_ATTR void VKAPI_CALL vkDestroyFramebuffer(VkDevice,VkFramebuffer,const VkAllocationCallbacks*){assert(device_alive);events.push_back("framebuffer");}
VKAPI_ATTR void VKAPI_CALL vkDestroyPipeline(VkDevice,VkPipeline p,const VkAllocationCallbacks*){
 assert(device_alive&&!busy_pipelines.contains(number(p))&&alive_pipelines.erase(number(p))==1);events.push_back("pipeline");++bundle_deaths;}
VKAPI_ATTR void VKAPI_CALL vkDestroyRenderPass(VkDevice,VkRenderPass,const VkAllocationCallbacks*){assert(device_alive);}
VKAPI_ATTR void VKAPI_CALL vkDestroyPipelineLayout(VkDevice,VkPipelineLayout,const VkAllocationCallbacks*){assert(device_alive);}
VKAPI_ATTR void VKAPI_CALL vkDestroyDescriptorSetLayout(VkDevice,VkDescriptorSetLayout,const VkAllocationCallbacks*){assert(device_alive);}
VKAPI_ATTR void VKAPI_CALL vkDestroyShaderModule(VkDevice,VkShaderModule,const VkAllocationCallbacks*){assert(device_alive);}
struct Draw {
 bool recycle_draw_resources{},submitted{},shared_retired_success{};
 VkDevice commands_device{};VkCommandPool commands_pool{};
 Gen5RetiredDescriptors::Resource recycling_descriptors;
 std::vector<VkDescriptorPool> descriptor_pools;
 Gen5GraphicsPipelineBundlePin pipeline_bundle;
 std::array<VkDescriptorSetLayout,2> set_layouts{};std::array<VkShaderModule,3> modules{};
 VkPipelineLayout pipeline_layout{};VkRenderPass render_pass{};VkFramebuffer framebuffer{};
 VkPipeline pipeline{};VkCommandBuffer command_buffer{};VkFence fence{};
};
struct Presenter {
 VkDevice device=handle<VkDevice>(10);VkCommandPool command_pool=handle<VkCommandPool>(11);
 Gen5GraphicsPipelineBundleCache graphics_pipeline_bundles{};
 Commands retired_graphics_commands;
 std::vector<Draw> deferred_draws;std::size_t deferred_draw_bytes{};
 Gen5EarlyDrawSubmission<VkCommandBuffer> early_draw_submission;
 bool early_draws_retired{},permanently_failed{};
 // This fixture owns PSOs only: sampled caches are empty, and their teardown
 // methods assert that no image/allocation ownership is silently omitted.
 struct EmptyLookup {unsigned live{};void ClearLookup(){assert(live==0);}} graphics_sampled_shared_images,graphics_cpu_linear_uploads,graphics_readonly_buffers;
 struct EmptyPool {unsigned live{};void CloseAndDrain(){assert(live==0);}} graphics_linear_allocation_pool;
 struct EmptyRetired {unsigned live{};template<class F>void Clear(F&&){assert(live==0);}} retired_graphics_descriptors,retired_publication_buffers;
};
// This PSO fixture keeps the recycling selector OFF. Its actual ON adapters
// are executed (including busy-prefix/failure paths) by the recycling suite.
template<class... T>void ReleaseGen5GraphicsCommands(T&&...){assert(false);}
template<class... T>void ReleaseGen5GraphicsDescriptors(T&&...){assert(false);}
void DestroyGen5RetiredDescriptors(Gen5RetiredDescriptors::Resource&){assert(false);}
template<class... T>void DestroyGen5PublicationBuffer(T&&...){assert(false);}
void CaptureGen5SharedSampledCounters(Presenter& p){assert(p.graphics_sampled_shared_images.live==0&&p.graphics_cpu_linear_uploads.live==0);}
void ClearGen5DeferredDrawsAfterRetirement(Presenter& presenter){
CLEAR
void DestroyGen5RetiredCommands(Commands::Resource& r){if(r.fence)vkDestroyFence(r.device,r.fence,nullptr);
 if(r.command_buffer)vkFreeCommandBuffers(r.device,r.pool,1,&r.command_buffer);r={};}
void StopAsyncPipelineState(Presenter&){events.push_back("stop");}
VkResult WaitForPresenterDeviceRetirement(Presenter&){++idle_calls;
 // Same contract as the production wait loop: a transient failure is retried
 // until true device idle or device loss; no early pin/resource release.
 if(idle_failures){--idle_failures;assert(!alive_pipelines.empty());++idle_calls;}
 busy_pipelines.clear();pending_commands.clear();events.push_back("retired");return VK_SUCCESS;}
void teardown(Presenter& presenter){
PREFIX
 assert(alive_pipelines.empty());device_alive=false;events.push_back("device");presenter={};
}
auto destroy_bundle=[](Gen5GraphicsPipelineBundle& b)noexcept{
 vkDestroyPipeline(b.device,b.pipeline,nullptr);vkDestroyRenderPass(b.device,b.render_pass,nullptr);
 vkDestroyPipelineLayout(b.device,b.pipeline_layout,nullptr);
 for(auto l:b.set_layouts)vkDestroyDescriptorSetLayout(b.device,l,nullptr);
 for(auto m:b.modules)if(m)vkDestroyShaderModule(b.device,m,nullptr);b={};};
Gen5GraphicsPipelineBundlePin make_bundle(){U id=next_id++;
 Gen5GraphicsPipelineBundle b{handle<VkDevice>(10),4,handle<VkPipeline>(id),handle<VkPipelineLayout>(id+100),
  {handle<VkDescriptorSetLayout>(id+200),handle<VkDescriptorSetLayout>(id+300)},handle<VkRenderPass>(id+400),
  {handle<VkShaderModule>(id+500),handle<VkShaderModule>(id+600),{}}};
 alive_pipelines.insert(id);Gen5GraphicsPipelineBundlePin p;assert(OwnGen5GraphicsPipelineBundle(b,destroy_bundle,p));return p;}
Draw queue(Gen5GraphicsPipelineBundlePin pipeline_bundle,U id){
 bool recycle_draw_resources=false;
 const auto commands_owner_device=handle<VkDevice>(10);const auto commands_owner_pool=handle<VkCommandPool>(11);
 const U descriptor_owner_generation=4;Gen5RetiredDescriptors::Shape descriptor_pool_shape{};
 Draw owned;VkDescriptorPool descriptor_pool=handle<VkDescriptorPool>(id+1000),gpu_detile_pool{},color_retile_pool{};
 auto set_layouts=pipeline_bundle->set_layouts;auto pipeline_layout=pipeline_bundle->pipeline_layout;
 auto render_pass=pipeline_bundle->render_pass;auto pipeline=pipeline_bundle->pipeline;
 auto vertex_module=pipeline_bundle->modules[0],pixel_module=pipeline_bundle->modules[1],geometry_module=pipeline_bundle->modules[2];
 auto framebuffer=handle<VkFramebuffer>(id+2000);auto command_buffer=handle<VkCommandBuffer>(id);auto fence=handle<VkFence>(id+3000);
 bool commands_deferred_owner{};
TRANSFER
 assert(commands_deferred_owner&&!pipeline_bundle&&!pipeline&&!pipeline_layout&&!render_pass&&!vertex_module&&!pixel_module&&!geometry_module);
 assert(!owned.pipeline&&!owned.pipeline_layout&&!owned.render_pass&&!owned.set_layouts[0]&&!owned.modules[0]&&owned.pipeline_bundle);
 assert(!framebuffer&&!command_buffer&&!fence&&owned.framebuffer&&owned.command_buffer&&owned.fence);
 return owned;
}
int main(){
 Fixture f;auto base=f.Key();
 for(auto completion:{Gen5JointPublicationCompletion::Rejected,Gen5JointPublicationCompletion::Retired,
   Gen5JointPublicationCompletion::RetiredError,Gen5JointPublicationCompletion::DeviceLost}){
   device_alive=true;Presenter p;std::array<VkCommandBuffer,16> commands{};
   for(unsigned i=0;i<16;++i){auto pin=make_bundle();auto key=base;key.words.back()=i;
     key.hash=Gen5GraphicsPipelineKeyDetail::Hash(key.words);assert(p.graphics_pipeline_bundles.Insert(key,pin));
     busy_pipelines.insert(number(pin->pipeline));p.deferred_draws.push_back(queue(pin,100+i));commands[i]=p.deferred_draws.back().command_buffer;
     pending_commands.insert(number(commands[i]));}
   // Selector park/LRU eviction drops lookup ownership only; all16 current
   // draw owners remain valid until the actual joint helper grants retirement.
   p.graphics_pipeline_bundles.Clear();assert(alive_pipelines.size()==16&&p.deferred_draws.size()==16);
   const auto plan=Gen5JointPublicationPlan<VkCommandBuffer,VkFence>::Build(true,true,commands,0,handle<VkCommandBuffer>(999),handle<VkFence>(998));
   auto release=[&](bool){busy_pipelines.clear();pending_commands.clear();ClearGen5DeferredDrawsAfterRetirement(p);};
   auto pending=Gen5SubmitJointPublication(plan,[]{return false;},[]{return Gen5JointPublicationCompletion::Rejected;},
      [](auto,auto){return Gen5JointPublicationCompletion::Pending;},release);
   assert(!pending.CanReleasePublication()&&alive_pipelines.size()==16&&p.deferred_draws.size()==16);
   events.clear();auto done=Gen5SubmitJointPublication(plan,[]{return false;},[]{return Gen5JointPublicationCompletion::Rejected;},
      [&](auto,auto){return completion;},release);
   assert(done.CanReleasePublication()&&p.deferred_draws.empty()&&alive_pipelines.empty());
   for(unsigned i=0;i<16;++i){const auto at=i*5;assert(events[at]=="command"&&events[at+1]=="fence"&&events[at+2]=="descriptors"&&
       events[at+3]=="framebuffer"&&events[at+4]=="pipeline");}
 }
 // Explicit teardown order releases both evicted draw pins and cache-only
 // owners before VkDevice destruction, including a transient idle failure.
 for(unsigned wait_failures:{0u,1u}){device_alive=true;Presenter p;
   auto pin=make_bundle();assert(p.graphics_pipeline_bundles.Insert(base,pin));p.deferred_draws.push_back(queue(pin,321));
   busy_pipelines.insert(number(pin->pipeline));pending_commands.insert(321);pin.reset();idle_failures=wait_failures;
   events.clear();teardown(p);assert(!device_alive&&p.deferred_draws.empty()&&p.graphics_pipeline_bundles.Count()==0);
   assert(events.front()=="stop"&&events[1]=="retired"&&events.back()=="device");
   assert(std::find(events.begin(),events.end(),"framebuffer")<std::find(events.begin(),events.end(),"pipeline"));}
 device_alive=true;
 // Completed cached command buffers may become INVALID when their old PSO is
 // evicted. Actual production command-cache Take MUST reset before next use.
 Presenter p;auto pin=make_bundle();const auto id=number(pin->pipeline);
 Commands::Resource r{p.device,p.command_pool,handle<VkCommandBuffer>(500),handle<VkFence>(501)};
 assert(p.retired_graphics_commands.Return(true,p.device,p.command_pool,r,{true,true,true,false,false},DestroyGen5RetiredCommands));
 pin.reset();invalid_commands.insert(500);Commands::Resource out;bool reset=false;
 assert(p.retired_graphics_commands.Take(true,p.device,p.command_pool,false,out,[&](const auto& c){
   assert(invalid_commands.erase(number(c.command_buffer))==1);reset=true;return true;},[&](const auto&){assert(reset);return true;},DestroyGen5RetiredCommands));
 assert(reset&&!invalid_commands.contains(500)&&!alive_pipelines.contains(id));DestroyGen5RetiredCommands(out);
}
'''.replace('CLEAR', clear).replace('PREFIX', prefix).replace('TRANSFER', transfer))

    def test_actual_presenter_creation_inputs_and_fresh_descriptor_builder(self):
        text = (ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        start = text.index('    const auto make_layout_bindings =', text.index('bool ExecuteVulkanGen5Graphics('))
        end = text.index('    backend_timing.Mark(2); // Descriptor layouts, render pass and shader modules.', start)
        descriptions = text[start:end]
        start = text.index('    const VkPipelineVertexInputStateCreateInfo vertex_input{', end)
        end = text.index('    prep_timing.Mark(4); // Vulkan image/state and program-buffer preparation.', start)
        fixed = text[start:end]
        writes = support.block(text, '    const auto update_stage_set =') + ';'
        fixture = r'''
#include "gen5_compute_recompiler.h"
#include "agc_blend_contract.h"
#include "agc_depth_attachment.h"
#include "agc_viewport_contract.h"
struct Observed {
 std::array<VkDescriptorSetLayoutCreateInfo,2> sets{};
 VkPipelineLayoutCreateInfo layout{};VkRenderPassCreateInfo pass{};
 std::array<VkShaderModuleCreateInfo,3> modules{};unsigned set_count{},module_count{};
 std::vector<U> writes,framebuffer_views;
 unsigned set_creates{},layout_creates{},pass_creates{},module_creates{},framebuffer_creates{};
} observed;
U next_handle=100;
VKAPI_ATTR VkResult VKAPI_CALL vkCreateDescriptorSetLayout(VkDevice,const VkDescriptorSetLayoutCreateInfo* i,const VkAllocationCallbacks*,VkDescriptorSetLayout* out){
 observed.sets[observed.set_count++]=*i;*out=handle<VkDescriptorSetLayout>(++next_handle);++observed.set_creates;return VK_SUCCESS;}
VKAPI_ATTR VkResult VKAPI_CALL vkCreatePipelineLayout(VkDevice,const VkPipelineLayoutCreateInfo* i,const VkAllocationCallbacks*,VkPipelineLayout* out){
 observed.layout=*i;*out=handle<VkPipelineLayout>(++next_handle);++observed.layout_creates;return VK_SUCCESS;}
VKAPI_ATTR VkResult VKAPI_CALL vkCreateRenderPass(VkDevice,const VkRenderPassCreateInfo* i,const VkAllocationCallbacks*,VkRenderPass* out){
 observed.pass=*i;*out=handle<VkRenderPass>(++next_handle);++observed.pass_creates;return VK_SUCCESS;}
VKAPI_ATTR VkResult VKAPI_CALL vkCreateFramebuffer(VkDevice,const VkFramebufferCreateInfo* i,const VkAllocationCallbacks*,VkFramebuffer* out){
 ++observed.framebuffer_creates;for(unsigned n=0;n<i->attachmentCount;++n)observed.framebuffer_views.push_back((U)(uintptr_t)i->pAttachments[n]);
 *out=handle<VkFramebuffer>(++next_handle);return VK_SUCCESS;}
VKAPI_ATTR VkResult VKAPI_CALL vkCreateShaderModule(VkDevice,const VkShaderModuleCreateInfo* i,const VkAllocationCallbacks*,VkShaderModule* out){
 observed.modules[observed.module_count++]=*i;*out=handle<VkShaderModule>(++next_handle);++observed.module_creates;return VK_SUCCESS;}
VKAPI_ATTR void VKAPI_CALL vkUpdateDescriptorSets(VkDevice,unsigned count,const VkWriteDescriptorSet* writes,unsigned,const VkCopyDescriptorSet*){
 for(unsigned i=0;i<count;++i){const auto& w=writes[i];for(U v:{U(w.dstBinding),U(w.dstArrayElement),U(w.descriptorCount),U(w.descriptorType)})observed.writes.push_back(v);
   for(unsigned j=0;j<w.descriptorCount;++j){if(w.pBufferInfo){const auto& b=w.pBufferInfo[j];for(U v:{(U)(uintptr_t)b.buffer,b.offset,b.range})observed.writes.push_back(v);}
     if(w.pImageInfo){const auto& im=w.pImageInfo[j];for(U v:{(U)(uintptr_t)im.sampler,(U)(uintptr_t)im.imageView,U(im.imageLayout)})observed.writes.push_back(v);}}}}
VkImageView Gen5ResolveSampledView(VkDevice,bool,unsigned,const Gen5ImageBinding&,VkImage,VkFormat,VkImageAspectFlags,unsigned,VkImageView view,VkImageView&){return view;}
template<class P>bool Gen5StripeResourcesReadOnly(const P&){return false;}
bool Gen5StripeShaderSafe(std::span<const uint32_t>){return false;}
bool g_mobile_gpu_enabled=true;
struct NativeImage {VkImage image{};VkImageView view{};VkFormat format{};VkImageAspectFlags aspect_mask{VK_IMAGE_ASPECT_COLOR_BIT};unsigned array_layers{1};bool mutable_depth_feedback{};struct {struct {VkImageUsageFlags usage{};} image;} published_sampled_creation;};
struct NativeBuffer {VkBuffer buffer{};VkDeviceSize size{},descriptor_offset{};};
struct TestDraw {
 U vertex_shader_address=1,pixel_shader_address=2;bool native_raster_domain=true,indexed=false;
 unsigned primitive_type=4,instance_count=1,color_write_mask=15;
 std::array<float,4> blend_constants{{0.25f,-0.0f,0.75f,1}};
 struct Color {unsigned format=10,number{},order{},blend{},mask=15;};
 struct {std::array<Color,8> slots;} color_targets;
};
struct PresenterDouble {
 VkDevice device=handle<VkDevice>(10);VkPhysicalDevice physical_device=handle<VkPhysicalDevice>(11);
 bool fragment_shading_rate_supported=true,fragment_shading_rate_2x2=true,raster_stripe_diagnostic=false;
 struct {bool Selects(U,U)const{return false;}} gpu_validation_scope;
 struct {VkFormatProperties FormatProperties(VkPhysicalDevice,VkFormat)const{VkFormatProperties p{};p.optimalTilingFeatures=VK_FORMAT_FEATURE_COLOR_ATTACHMENT_BLEND_BIT;return p;}} gen5_format_capabilities;
};
Gen5GraphicsPipelineKey prepare(U fresh_resource,bool geometry,bool change_fixed){
 observed={};PresenterDouble presenter;TestDraw draw;
 if(change_fixed)draw.blend_constants[0]=0.5f;
 Gen5ComputeProgramInfo vertex_program,pixel_program;
 vertex_program.descriptors={{0,3,{0}},{17,5,{}}};
 pixel_program.descriptors={{1,7,{0}},{13,9,{0}},{7,11,{1}}};
 pixel_program.images.resize(2);
 constexpr unsigned primary_slot=0,color_count=1,color_mask=1,render_width=960,render_height=540;
 const bool readonly_depth_borrow=false;
 std::array<NativeImage,8> color_images{};color_images[0].format=VK_FORMAT_R8G8B8A8_UNORM;color_images[0].view=handle<VkImageView>(fresh_resource);
 AgcDepthAttachment depth_attachment;depth_attachment.active=true;depth_attachment.depth_test=true;depth_attachment.depth_write=true;
 depth_attachment.depth_compare=VK_COMPARE_OP_LESS;depth_attachment.stencil_test=true;depth_attachment.front.reference=9;
 NativeImage depth_target;depth_target.format=VK_FORMAT_D32_SFLOAT_S8_UINT;depth_target.view=handle<VkImageView>(fresh_resource+1);
 std::array<VkDescriptorSetLayout,2> set_layouts{};VkPipelineLayout pipeline_layout{};VkRenderPass render_pass{};VkFramebuffer framebuffer{};
 VkShaderModule vertex_module{},pixel_module{},geometry_module{};
 std::array<uint32_t,4> vertex_code{{0x07230203,1,2,3}},pixel_code{{0x07230203,4,5,6}};
 std::span<const uint32_t> effective_vertex_spirv=vertex_code,effective_pixel_spirv=pixel_code;
 struct {std::vector<uint32_t> geometry;} geometry_bridge;if(geometry)geometry_bridge.geometry={0x07230203,7,8,9};
 struct {void Mark(unsigned){}} backend_timing;
 const auto fail=[](const char*,VkResult)->Gen5GraphicsPipelineKey{assert(false);return {};};
 const auto reject=[](const char*)->Gen5GraphicsPipelineKey{assert(false);return {};};
 const auto cleanup=[]{assert(false);};
DESCRIPTIONS
 std::vector<VkVertexInputBindingDescription> fetch_bindings{{0,16,VK_VERTEX_INPUT_RATE_VERTEX}};
 std::vector<VkVertexInputAttributeDescription> fetch_attributes{{1,0,VK_FORMAT_R32G32_SFLOAT,4}};
 AgcViewport guest_viewport{0,0,960,540,0,1};struct {int x{},y{};unsigned width=960,height=540;} guest_scissor;
 const unsigned host_vertex_count=6;bool diagnostic_stripes_used{};AgcBlendContract blend_contract;
 const uint8_t export_mapping=0xe4;
FIXED
 Gen5GraphicsPipelineKey key;
 assert(MakeGen5GraphicsPipelineKey({presenter.device,4,&pipeline_info,{observed.modules.data(),observed.module_count},
   observed.sets,&observed.layout,&observed.pass,false,false},key));
 // Execute the REAL per-draw descriptor writer with current image/buffer
 // handles. Neither these writes nor their resources enter the PSO key.
WRITES
 const std::vector<NativeBuffer> buffers{{handle<VkBuffer>(fresh_resource+10),64}};
 const NativeBuffer flattened{handle<VkBuffer>(fresh_resource+11),128},user_data{handle<VkBuffer>(fresh_resource+12),256};
 const std::array<NativeImage,2> images{{{handle<VkImage>(fresh_resource+20),handle<VkImageView>(fresh_resource+21),VK_FORMAT_R8_UNORM},
   {handle<VkImage>(fresh_resource+22),handle<VkImageView>(fresh_resource+23),VK_FORMAT_R8_UNORM}}};
 std::array<VkImageView,2> sampled{};const std::array<VkSampler,1> samplers{{handle<VkSampler>(fresh_resource+30)}};
 assert(update_stage_set(vertex_program,buffers,{},flattened,user_data,{}, {}, {},handle<VkDescriptorSet>(1)));
 assert(update_stage_set(pixel_program,buffers,{},flattened,user_data,images,sampled,samplers,handle<VkDescriptorSet>(2)));
 return key;
}
int main(){
 for(bool geometry:{false,true}){
   auto first=prepare(10000,geometry,false);const auto writes=observed.writes,views=observed.framebuffer_views;
   assert(observed.set_creates==2&&observed.layout_creates==1&&observed.pass_creates==1&&observed.module_creates==(geometry?3u:2u)&&observed.framebuffer_creates==1);
   auto changed_resources=prepare(20000,geometry,false);
   assert(first==changed_resources&&observed.writes!=writes&&observed.framebuffer_views!=views);
   auto changed_static=prepare(20000,geometry,true);assert(!(first==changed_static));
 }
}
'''.replace('DESCRIPTIONS', descriptions).replace('FIXED', fixed).replace('WRITES', writes)


        fixture=fixture.replace('struct PresenterDouble {',r'''
#include <string>
#ifndef LSX4_PS5_DESKTOP_PATH
#define LSX4_PS5_DESKTOP_PATH 1
#define TEST_ARTIFACT_HEADER_ONLY 1
#endif
#include "gen5_async_graphics_artifacts.h"
#ifdef TEST_ARTIFACT_HEADER_ONLY
#undef LSX4_PS5_DESKTOP_PATH
#undef TEST_ARTIFACT_HEADER_ONLY
#endif
namespace Lsx4::Ps5Desktop {
bool OptimizeGen5SpirvCandidate(std::span<const uint32_t> code,std::vector<uint32_t>& out,std::string&){
 out.assign(code.begin(),code.end());return true;
}
}
enum {ANDROID_LOG_INFO};
int __android_log_print(int,const char*,const char*,...){return 0;}
struct PresenterDouble {
 bool final_graphics_artifact_optimization{},graphics_pipeline_fingerprint_lookup{};
 std::unique_ptr<Gen5AsyncGraphicsArtifacts> graphics_artifact_worker;
''')
        self.execute(fixture)


        start = text.index('    Gen5GraphicsPipelineBundlePin pipeline_bundle;', text.index('bool ExecuteVulkanGen5Graphics('))
        end = text.index('#endif', start)
        policy = text[start:end]
        start = text.index('    prep_timing.Mark(4); // Vulkan image/state and program-buffer preparation.', end)
        end = text.index('    if (g_mobile_gpu_enabled &&', start)
        adapter = text[start:end]
        start = text.index('    std::vector<VkDescriptorPoolSize> pool_sizes;', end)
        allocations = text[start:text.index('    const auto update_stage_set =', start)]
        start = text.index('    if (vertex_program.push_constant_size != 0u) {', text.index('    const VkRenderPassBeginInfo render_begin{', end))
        pushes = text[start:text.index('    for (std::size_t i=0;i<fetch_attributes.size();++i)', start)]
        start = text.index('        if (pipeline_bundle) {', text.index('    const auto cleanup =', text.index('bool ExecuteVulkanGen5Graphics(')))
        end = text.index('        for (const auto sampler : samplers)', start)
        cleanup = '#if defined(LSX4_PS5_DESKTOP_PATH)\n' + text[start:end]
        extra = r'''
unsigned pipeline_creates{},pipeline_destroys{},framebuffer_destroys{},fail_create{},create_index{},inject_owner_failure{};
unsigned descriptor_pool_creates{},descriptor_set_allocations{};
std::set<U> vk_alive;
std::vector<U> push_words;
bool fail_here(){return fail_create&&++create_index==fail_create;}
VKAPI_ATTR VkResult VKAPI_CALL vkCreateGraphicsPipelines(VkDevice,VkPipelineCache,unsigned count,const VkGraphicsPipelineCreateInfo* i,
 const VkAllocationCallbacks*,VkPipeline* out){assert(count==1&&i->layout&&i->renderPass);for(unsigned j=0;j<i->stageCount;++j)assert(i->pStages[j].module);
 if(fail_here())return VK_ERROR_OUT_OF_HOST_MEMORY;*out=handle<VkPipeline>(++next_handle);vk_alive.insert(next_handle);++pipeline_creates;
 if(inject_owner_failure==1)fail_new=true;if(inject_owner_failure==2)fail_new_after=2;return VK_SUCCESS;}
VKAPI_ATTR void VKAPI_CALL vkDestroyPipeline(VkDevice,VkPipeline h,const VkAllocationCallbacks*){assert(vk_alive.erase((U)(uintptr_t)h)==1);++pipeline_destroys;}
VKAPI_ATTR void VKAPI_CALL vkDestroyFramebuffer(VkDevice,VkFramebuffer h,const VkAllocationCallbacks*){assert(vk_alive.erase((U)(uintptr_t)h)==1);++framebuffer_destroys;}
VKAPI_ATTR void VKAPI_CALL vkDestroyRenderPass(VkDevice,VkRenderPass h,const VkAllocationCallbacks*){assert(vk_alive.erase((U)(uintptr_t)h)==1);}
VKAPI_ATTR void VKAPI_CALL vkDestroyPipelineLayout(VkDevice,VkPipelineLayout h,const VkAllocationCallbacks*){assert(vk_alive.erase((U)(uintptr_t)h)==1);}
VKAPI_ATTR void VKAPI_CALL vkDestroyDescriptorSetLayout(VkDevice,VkDescriptorSetLayout h,const VkAllocationCallbacks*){assert(vk_alive.erase((U)(uintptr_t)h)==1);}
VKAPI_ATTR void VKAPI_CALL vkDestroyShaderModule(VkDevice,VkShaderModule h,const VkAllocationCallbacks*){assert(vk_alive.erase((U)(uintptr_t)h)==1);}
VKAPI_ATTR VkResult VKAPI_CALL vkCreateDescriptorPool(VkDevice,const VkDescriptorPoolCreateInfo* i,const VkAllocationCallbacks*,VkDescriptorPool* out){
 assert(i->maxSets==2&&i->poolSizeCount==4);if(fail_here())return VK_ERROR_OUT_OF_HOST_MEMORY;
 *out=handle<VkDescriptorPool>(++next_handle);vk_alive.insert(next_handle);++descriptor_pool_creates;return VK_SUCCESS;}
VKAPI_ATTR VkResult VKAPI_CALL vkAllocateDescriptorSets(VkDevice,const VkDescriptorSetAllocateInfo* i,VkDescriptorSet* out){
 assert(i->descriptorPool&&i->descriptorSetCount==1&&*i->pSetLayouts);if(fail_here())return VK_ERROR_OUT_OF_HOST_MEMORY;
 *out=handle<VkDescriptorSet>(++next_handle);++descriptor_set_allocations;return VK_SUCCESS;}
VKAPI_ATTR void VKAPI_CALL vkDestroyDescriptorPool(VkDevice,VkDescriptorPool h,const VkAllocationCallbacks*){assert(vk_alive.erase((U)(uintptr_t)h)==1);}
template<class State>void DriverPushConstants(State&,VkCommandBuffer,VkPipelineLayout layout,VkShaderStageFlags stages,unsigned offset,unsigned size,const void* data){
 assert(layout&&size==4);push_words.push_back(stages);push_words.push_back(offset);push_words.push_back(*static_cast<const uint32_t*>(data));}
template<class P>VkPipelineCache UseGen5GraphicsPipelineArtifacts(P&){return {};}
'''
        fixture = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "gen5_retired_descriptor_cache.h"\n#include "gen5_mutable_depth_feedback.h"\n#include "gen5_tile_pass_batch.h"\n#include "gen5_deferred_draw_admission.h"\nusing Gen5RetiredDescriptors=Gen5RetiredDescriptorCache<VkDevice,VkDescriptorPool>;\n#include <chrono>\n' + fixture
        extra += '\ntemplate<class P>bool TakeGen5GraphicsDescriptors(P&,bool enabled,const Gen5RetiredDescriptors::Shape&,VkDescriptorPool&){assert(!enabled);return false;}\n'
        fixture = fixture.replace('#define LSX4_PS5_DESKTOP_PATH 1', '#define LSX4_PS5_DESKTOP_PATH 1\nextern unsigned fail_new_after;')


        fixture = 'unsigned fail_new_after{};\n' + fixture
        fixture = fixture.replace('U next_handle=100;', 'U next_handle=100;\n' + extra)
        for kind in ('VkDescriptorSetLayout', 'VkPipelineLayout', 'VkRenderPass', 'VkFramebuffer', 'VkShaderModule'):
            assignment = '*out=handle<' + kind + '>(++next_handle);'
            fixture = fixture.replace(assignment, assignment + 'vk_alive.insert(next_handle);')

        for name in ('vkCreateDescriptorSetLayout', 'vkCreatePipelineLayout', 'vkCreateRenderPass',
                     'vkCreateFramebuffer', 'vkCreateShaderModule'):
            marker = fixture.index('{', fixture.index('VKAPI_ATTR VkResult VKAPI_CALL ' + name)) + 1
            fixture = fixture[:marker] + '\n if(fail_here())return VK_ERROR_OUT_OF_HOST_MEMORY;' + fixture[marker:]
        fixture = fixture.replace(' bool fragment_shading_rate_supported=true,', r'''
 bool graphics_pipeline_bundle_diagnostic{},permanently_failed{},render_capture{};
 bool gpu_detile_verify{},resident_attachment_flow{},tile_pass_batch{},tile_execute{},reference_combat_flow{};
 bool readonly_depth_tile_pass{},gpu_stage_probe_diagnostic{},stage_timing_diagnostic{};
 unsigned gpu_detile_rows_verified{},gpu_detile_verified{};
 U graphics_pipeline_device_generation=4;
 Gen5GraphicsPipelineBundleCache graphics_pipeline_bundles{};
 struct {U selected_draws{},key_refusals{},pipeline_create_calls{},module_create_calls{},set_layout_create_calls{},
   pipeline_layout_create_calls{},render_pass_create_calls{},pipeline_create_wall_ns{},pipeline_create_max_ns{};} graphics_pipeline_bundle_stats;
 bool fragment_shading_rate_supported=true,''')
        fixture = fixture.replace('struct {bool Selects(U,U)const{return false;}} gpu_validation_scope;',
                                  'struct {bool enabled{};bool Selects(U,U)const{return enabled;}} gpu_validation_scope;')
        fixture = fixture.replace('Gen5GraphicsPipelineKey prepare(U fresh_resource,bool geometry,bool change_fixed){',
                                  'Gen5GraphicsPipelineKey prepare(PresenterDouble& presenter,U fresh_resource,bool geometry,bool change_fixed){')
        fixture = fixture.replace('observed={};PresenterDouble presenter;TestDraw draw;', 'observed={};TestDraw draw;')
        fixture = fixture.replace(' VkShaderModule vertex_module{},pixel_module{},geometry_module{};',
                                  ' bool recycle_draw_resources=false;Gen5RetiredDescriptors::Shape descriptor_pool_shape{};\n VkDescriptorPool descriptor_pool{};VkDescriptorSet vertex_set{},pixel_set{};VkPipeline pipeline{};VkShaderModule vertex_module{},pixel_module{},geometry_module{};')
        fixture = fixture.replace(' pixel_program.images.resize(2);', r'''
 pixel_program.images.resize(2);
 VkImageAspectFlags mutable_feedback_aspects{};
 bool lazy_tile_objects{},adopt_colors{},adopt_depth{},depth_only_flow{},commands_may_defer{},defer_colors{};
 struct DetileJob {struct {bool rows{};} dispatch;};std::vector<DetileJob> gpu_detile_jobs;
 std::vector<unsigned> color_retile_jobs;Gen5TilePassKey lazy_tile_key{};
 vertex_program.push_constant_size=4;pixel_program.push_constant_size=4;pixel_program.push_constant_offset=16;
 vertex_program.packed_user_data={uint32_t(fresh_resource)};pixel_program.packed_user_data={uint32_t(fresh_resource+1)};
''')
        fixture = fixture.replace(' const auto fail=[](const char*,VkResult)->Gen5GraphicsPipelineKey{assert(false);return {};};', '')
        fixture = fixture.replace(' const auto cleanup=[]{assert(false);};', policy + '\n const auto cleanup=[&]{\n if(descriptor_pool)vkDestroyDescriptorPool(presenter.device,descriptor_pool,nullptr);\n' + cleanup + r'''
 descriptor_pool={};
 pipeline={};pipeline_layout={};set_layouts={};render_pass={};framebuffer={};vertex_module=pixel_module=geometry_module={};
 };
 const auto fail=[&](const char*,VkResult)->Gen5GraphicsPipelineKey{cleanup();return {};};
''')
        before = ''' Gen5GraphicsPipelineKey key;
 assert(MakeGen5GraphicsPipelineKey({presenter.device,4,&pipeline_info,{observed.modules.data(),observed.module_count},
   observed.sets,&observed.layout,&observed.pass,false,false},key));'''
        fixture = fixture.replace(before, r'''
 Gen5GraphicsPipelineKey key;
 const std::array<VkShaderModuleCreateInfo,3> key_modules{{
  {VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,nullptr,0,effective_vertex_spirv.size_bytes(),effective_vertex_spirv.data()},
  {VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,nullptr,0,effective_pixel_spirv.size_bytes(),effective_pixel_spirv.data()},
  {VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO,nullptr,0,geometry_bridge.geometry.size()*4,geometry_bridge.geometry.data()}}};
 assert(MakeGen5GraphicsPipelineKey({presenter.device,4,&pipeline_info,std::span(key_modules).first(stages.size()),
   bundle_set_infos,&layout_info,&render_pass_info,false,false},key));
 struct {void Mark(unsigned){}} prep_timing,draw_timing;
''' + adapter + allocations)
        fixture = fixture.replace(' return key;\n}', ' struct {} driver_state;VkCommandBuffer command_buffer{};\n' + pushes + '\n return key;\n}')
        fixture = fixture.replace('handle<VkDescriptorSet>(1)))', 'vertex_set))').replace('handle<VkDescriptorSet>(2)))', 'pixel_set))')
        fixture = fixture.replace(' return key;\n}', ' cleanup();return key;\n}')
        start = fixture.index('int main(){')
        fixture = fixture[:start] + r'''
int main(){
 for(bool geometry:{false,true})for(bool on:{false,true}){
   PresenterDouble p;p.graphics_pipeline_bundle_diagnostic=on;
   push_words.clear();const auto pool_before=descriptor_pool_creates,sets_before=descriptor_set_allocations;
   const auto before=pipeline_creates;
   auto first=prepare(p,10000,geometry,false);const auto writes=observed.writes,views=observed.framebuffer_views;
   const auto first_pushes=push_words;push_words.clear();
   assert(!first.words.empty()&&observed.set_creates==2&&observed.module_creates==(geometry?3u:2u)&&observed.framebuffer_creates==1);
   auto second=prepare(p,20000,geometry,false);
   assert(push_words!=first_pushes&&!push_words.empty());push_words.clear();
   assert(descriptor_pool_creates==pool_before+2&&descriptor_set_allocations==sets_before+4);
   assert(first==second&&observed.writes!=writes&&observed.framebuffer_views!=views&&observed.framebuffer_creates==1);
   assert(observed.set_creates==(on?0u:2u)&&observed.layout_creates==(on?0u:1u)&&observed.pass_creates==(on?0u:1u)&&
     observed.module_creates==(on?0u:geometry?3u:2u)&&pipeline_creates-before==(on?1u:2u));
   assert(p.graphics_pipeline_bundles.stats.hits==(on?1u:0u));
   auto changed=prepare(p,30000,geometry,true);assert((first==changed)==on);
   assert(observed.set_creates==(on?0u:2u)&&observed.module_creates==(on?0u:geometry?3u:2u));
   assert(p.graphics_pipeline_bundles.stats.hits==(on?2u:0u));
   // Capture/instrumentation remain actual original eager creation routes.
   for(unsigned capture=0;capture<2;++capture){p.render_capture=capture==0;p.gpu_validation_scope.enabled=capture==1;
     const auto hits=p.graphics_pipeline_bundles.stats.hits;prepare(p,40000,geometry,false);
     assert(observed.set_creates==2&&observed.module_creates==(geometry?3u:2u)&&p.graphics_pipeline_bundles.stats.hits==hits);}
 }
 assert(pipeline_creates==pipeline_destroys);
 // Every cold VkCreate failure preserves partial-handle exclusive cleanup;
 // no incomplete pipeline bundle ever enters the lookup cache.
 for(unsigned failure=1;failure<=12;++failure){PresenterDouble p;p.graphics_pipeline_bundle_diagnostic=true;
   fail_create=failure;create_index=0;auto key=prepare(p,50000,true,false);fail_create=0;
   assert(key.words.empty());if(failure<=9)assert(p.graphics_pipeline_bundles.Count()==0&&vk_alive.empty());
   else assert(p.graphics_pipeline_bundles.Count()==1);}
 for(unsigned host_failure:{1u,2u}){PresenterDouble p;p.graphics_pipeline_bundle_diagnostic=true;
   inject_owner_failure=host_failure;auto key=prepare(p,60000,true,false);inject_owner_failure=0;
   assert(!key.words.empty()&&p.graphics_pipeline_bundles.Count()==0&&vk_alive.empty());}
 {PresenterDouble p;p.graphics_pipeline_bundle_diagnostic=true;prepare(p,70000,true,false);
  const auto creates=pipeline_creates;fail_create=1;create_index=0;auto key=prepare(p,80000,true,false);fail_create=0;
  assert(key.words.empty()&&p.graphics_pipeline_bundles.stats.hits==1&&pipeline_creates==creates&&p.graphics_pipeline_bundles.Count()==1);}
 {PresenterDouble p;p.graphics_pipeline_bundle_diagnostic=true;p.final_graphics_artifact_optimization=true;
  p.graphics_artifact_worker=std::make_unique<Gen5AsyncGraphicsArtifacts>();
  auto original_key=prepare(p,90000,false,false);
  assert(p.graphics_artifact_worker->Stats().queued==2);
  const auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(10);
  while(p.graphics_artifact_worker->Stats().completed!=2){assert(std::chrono::steady_clock::now()<deadline);std::this_thread::yield();}
  const auto creates=pipeline_creates;auto optimized_key=original_key;
  assert(SetGen5GraphicsPipelineArtifactPolicy(optimized_key,true));
  prepare(p,100000,false,false);assert(pipeline_creates==creates+1&&p.graphics_pipeline_bundles.Count()==2);
  assert(p.graphics_pipeline_bundles.Find(original_key)&&p.graphics_pipeline_bundles.Find(optimized_key));
  prepare(p,110000,false,false);assert(pipeline_creates==creates+1&&observed.module_creates==0);
  assert(p.graphics_artifact_worker->Stats().queued==2);
  p.graphics_pipeline_fingerprint_lookup=true;
  const auto fingerprint_hits=p.graphics_pipeline_bundles.stats.fingerprint_hits;
  prepare(p,120000,false,false);
  assert(pipeline_creates==creates+1&&observed.module_creates==0);
  assert(p.graphics_pipeline_bundles.stats.fingerprint_hits==fingerprint_hits+1);
  p.graphics_pipeline_bundles.Clear();
  prepare(p,130000,false,false);
  assert(pipeline_creates==creates+2&&p.graphics_pipeline_bundles.Count()==1);
  const auto before_fixed=pipeline_creates;
  prepare(p,140000,false,true);
  assert(pipeline_creates==before_fixed);
  p.fragment_shading_rate_2x2=false;
  prepare(p,150000,false,false);
  assert(pipeline_creates==before_fixed+1);
 }
 assert(pipeline_creates==pipeline_destroys&&vk_alive.empty());
}
'''


        preamble = PREAMBLE.replace('bool fail_new{};', 'bool fail_new{};extern unsigned fail_new_after;').replace(
            'if(fail_new){', 'if(fail_new_after&&!--fail_new_after)throw std::bad_alloc();if(fail_new){')
        fixture = fixture.replace(
            'std::array<uint32_t,4> vertex_code{{0x07230203,1,2,3}},pixel_code{{0x07230203,4,5,6}};',
            'std::array<uint32_t,6> vertex_code{{0x07230203,0x10000,0,10,0,1}},pixel_code{{0x07230203,0x10000,0,10,0,2}};')
        self.execute(fixture, preamble=preamble)


if __name__ == '__main__':
    unittest.main()
