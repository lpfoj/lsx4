"""Actual native CI construction -> queued admission, no synthetic good CI.

Driver PFNs/capabilities are explicit host seams. This census establishes SOURCE
coverage only; it does not attribute a live cumulative refusal to a specific CI.
"""
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests import test_ps5_shared_sampled_shape_coverage_execution as native
from tests import test_exact_snapshot_retry_execution as support

BASE = native.ROOT/'src/executor/ps5_desktop'
SOURCE = BASE/'vulkan_presenter.cpp'


class NativeCreationBoundary(unittest.TestCase):
    def execute(self, source):
        compiler, env, msvc = support.compiler_command()
        roots = (BASE, native.ROOT/'externals/vulkan-headers/include')
        include = ['/I'+str(p) for p in roots] if msvc else [x for p in roots for x in ('-I', str(p))]
        with tempfile.TemporaryDirectory(prefix='lsx4-native-ci-boundary-') as directory:
            cpp, exe = Path(directory)/'test.cpp', Path(directory)/'test.exe'
            cpp.write_text(source)
            args = [str(cpp), '/Fe:'+str(exe)] if msvc else [str(cpp), '-o', str(exe)]
            built = subprocess.run(compiler+include+args,cwd=directory,env=env,capture_output=True,text=True)
            self.assertEqual(built.returncode,0,built.stdout+built.stderr)
            run = subprocess.run([str(exe)],cwd=directory,capture_output=True,text=True)
            if run.stdout: print(run.stdout,flush=True)
            self.assertEqual(run.returncode,0,run.stdout+run.stderr)

    def fixture(self):
        generated=[]
        fixture=native.SharedSampledShapeCoverage()
        fixture.execute=lambda source,**options:generated.append(options.get('preamble','')+source)
        fixture.test_actual_create_image_ci_keeps_raw_extents_format_usage_and_caps()
        preamble=generated[0].split('int main(){',1)[0]
        preamble=preamble.replace('graphics_readonly_buffers_diagnostic{};',
            'graphics_readonly_buffers_diagnostic{},queued_output_flow=true;\n'
            'struct{unsigned creation_refusals{};}queued_output_stats;')
        preamble=preamble.replace('r->size=8192;', 'r->size=8u*1024u*1024u;')
        text=SOURCE.read_text()
        create=support.block(text,'const auto create_image =')+';\n'
        rt=support.block(text,'Gen5GuestFormat GetGen5RenderTargetFormat(')
        return preamble+'\n#include "gen5_queued_color_admission.h"\n#include <cstdio>\n#include <set>\n'+rt+r'''
bool actual_create(Presenter&presenter,NativeImage&image,VkImageUsageFlags usage){
 bool reuse_images=false;VkResult image_create_failure=VK_SUCCESS;
'''+create+r'''
 return create_image(image,128,128,1,1,usage,9);
}
'''

    def test_source_native_color_census_covers_publication_without_widening_sampled_views(self):
        self.execute(self.fixture()+r'''
int main(){Presenter p;std::set<unsigned>accepted,sampled_refused;unsigned tuples{};
 constexpr auto usage=VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT;
 for(unsigned layout=0;layout<32;++layout)for(unsigned type=0;type<16;++type)for(unsigned order=0;order<4;++order){
  auto format=GetGen5RenderTargetFormat(layout,type,order);if(format.vulkan==VK_FORMAT_UNDEFINED)continue;
  NativeImage n;n.format=format.vulkan;n.element_bytes=format.element_bytes;
  assert(actual_create(p,n,usage)&&n.published_sampled_creation.admitted);++tuples;
  const auto bits=std::countr_zero(65536u/format.element_bytes);
  const auto bw=1u<<((bits+1u)/2u),bh=1u<<(bits/2u);
  const auto guest=size_t((128u+bw-1)/bw)*((128u+bh-1)/bh)*65536u;
  Gen5PublishedSampledImage shape{0x10000,128,128,27,format.element_bytes,n.format,guest,size_t(128*128)*format.element_bytes};
  Gen5PublishedSampledReceipt receipt;receipt.enabled=receipt.final_release=receipt.native_color=receipt.exclusive_owner=true;
  receipt.sampled_creation_admitted=true;receipt.device=receipt.producer_device=p.device;
  receipt.device_generation=receipt.producer_generation=p.graphics_pipeline_device_generation;
  receipt.image=n.image;receipt.memory=n.memory;receipt.identity_view=n.view;receipt.allocation_bytes=n.allocation_bytes;
  receipt.retired_layout=VK_IMAGE_LAYOUT_GENERAL;Gen5PublishedSampledKey key{};bool sampleable=true;
  auto ok=Gen5QueuedColorCreationCompatible(receipt,shape,n.published_sampled_creation.image,
   n.published_sampled_creation.view,key,sampleable);
  assert(ok&&!sampleable&&key[0]==UINT64_C(0x5155455545445241));
  accepted.insert(unsigned(n.format));
  if(!Gen5PublishedSampledElementBytes(n.format)){
   assert(!Gen5PublishedSampledShapeEligible(shape));
   Gen5PublishedSampledKey old_key{77};const auto before=old_key;
   assert(!Gen5PlannedSampledCreationCompatible(receipt,shape,n.published_sampled_creation.image,
    n.published_sampled_creation.view,old_key)&&old_key==before);
   sampled_refused.insert(unsigned(n.format));
  }
 }
 assert(tuples==58&&accepted.size()==44&&sampled_refused.size()==18);
 assert(accepted.contains(unsigned(VK_FORMAT_B10G11R11_UFLOAT_PACK32)));
 assert(sampled_refused.contains(unsigned(VK_FORMAT_B8G8R8A8_UNORM))&&sampled_refused.contains(unsigned(VK_FORMAT_A2B10G10R10_UNORM_PACK32)));
 std::printf("SOURCE census nativeTuples=%u publicationFormats=%zu originalSampledStillRefused=%zu\n",tuples,accepted.size(),sampled_refused.size());
 std::puts("No live attribution or FPS proof.");
}
''')

    def test_actual_depth_create_and_pending_metadata_transfer_pass_unchanged_ci_guard(self):
        text=SOURCE.read_text()
        pending=support.block(text,'struct Gen5PendingColor {')+';\n'+support.block(text,'struct Gen5PendingColors {')+';\n'
        guard=support.block(text,'if (!created.admitted || created.generation != presenter.graphics_pipeline_device_generation ||')

        guard=guard.replace('return Gen5DeferOutputResult::Fallback;', 'return false;')
        start=text.index('pending_colors.depth_image={depth_attachment.depth_address,depth_target.image,depth_target.memory,')
        end=text.index('pending_colors.depth_addresses=depth_addresses;',start)
        transfer=text[start:end]
        self.execute(self.fixture()+'\nusing Gen5PublishedSampledCreation=Creation;\n'+pending+r'''
bool actual_depth_admission(Presenter&presenter,const Gen5PendingColors&pending){
 const auto&depth=pending.depth_image;const auto&created=depth.sampled_creation;
 constexpr auto usage=VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT;
'''+guard+r'''
 return true;
}
int main(){Presenter presenter;unsigned checked{};
 for(auto format:{VK_FORMAT_D16_UNORM,VK_FORMAT_D32_SFLOAT,VK_FORMAT_D16_UNORM_S8_UINT,VK_FORMAT_D32_SFLOAT_S8_UINT,VK_FORMAT_S8_UINT}){
  NativeImage depth_target;depth_target.format=format;
  depth_target.aspect_mask=format==VK_FORMAT_S8_UINT?VK_IMAGE_ASPECT_STENCIL_BIT:
   format==VK_FORMAT_D16_UNORM||format==VK_FORMAT_D32_SFLOAT?VK_IMAGE_ASPECT_DEPTH_BIT:
   VK_IMAGE_ASPECT_DEPTH_BIT|VK_IMAGE_ASPECT_STENCIL_BIT;
  constexpr auto usage=VK_IMAGE_USAGE_DEPTH_STENCIL_ATTACHMENT_BIT|VK_IMAGE_USAGE_TRANSFER_SRC_BIT|VK_IMAGE_USAGE_TRANSFER_DST_BIT;
  assert(actual_create(presenter,depth_target,usage));Gen5PendingColors pending_colors;
  pending_colors.width=pending_colors.height=128;
  struct{uint64_t depth_address=0x10000;}depth_attachment;
'''+transfer+r'''
  assert(actual_depth_admission(presenter,pending_colors));
  auto bad=pending_colors;bad.depth_image.sampled_creation.view.image=H<VkImage>(99);
  assert(!actual_depth_admission(presenter,bad));++checked;
 }
 assert(checked==5&&presenter.queued_output_stats.creation_refusals==5);
 std::puts("Actual fresh depth create -> ORIGINAL pending CI transfer -> ORIGINAL admission:5 formats PASS; handle mismatch refused.");
}
''')


if __name__=='__main__':unittest.main()
