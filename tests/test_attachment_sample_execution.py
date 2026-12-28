"""Execute the production MSAA policy against exact format/usage masks."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
SOURCE = r'''
#include "video_core/renderer_vulkan/vk_attachment_samples.h"
#include <iostream>
#include <stdexcept>
using namespace Vulkan;
using Requests = std::array<AttachmentSampleRequest, 8>;
void require(bool ok, const char* why) { if (!ok) throw std::runtime_error(why); }
int main() {
    try {
        require(NeedsRoleScopedColorSamples(1,1,7),
                "guest 1x color must keep future 2x/4x depth-compatible backing");
        require(!NeedsRoleScopedColorSamples(1,7,7),"no change when universal supports all counts");
        require(!NeedsRoleScopedColorSamples(1,7,1),"narrow usage cannot lose capabilities");
        require(!NeedsRoleScopedColorSamples(1,1,0),"unsupported render target cannot be selected");
        require(NeedsRoleScopedColorSamples(2,1,7),"existing guest MSAA fallback retained");
        require(!NeedsRoleScopedColorSamples(8,1,7),"unsupported guest count keeps old fallback");
        for (unsigned universal=1; universal<128; universal+=2) {
            for (unsigned render=1; render<128; render+=2) {
                require(NeedsRoleScopedColorSamples(1,universal,render) ==
                        bool(render & ~universal & 0x7e),"exact future-count capability decision");
                for (unsigned q=2; q<=64; q*=2) {
                    require(NeedsRoleScopedColorSamples(q,universal,render) ==
                            (!(universal&q) && (render&q)),"existing multisample policy unchanged");
                }
            }
        }
        Requests r{};
        r[0] = {8, 0xf};
        // Exact image masks can exceed the guaranteed global mask 0x7.
        auto a = ResolveAttachmentSampleCounts(r, std::uint8_t{8}, false);
        require(a && a->raster == 8 && a->depth == 8 && a->color[0] == 8,
                "exact 8x images must preserve 8x rasterization");
        for (int i=1; i<8; ++i) require(a->color[i]==0,"inactive color slot");
        a = ResolveAttachmentSampleCounts(r, std::nullopt, false);
        require(a && a->raster==8 && a->depth==1,"inactive depth cannot clamp color");
        r[0].supported = 0x7;
        a = ResolveAttachmentSampleCounts(r, std::uint8_t{4}, false);
        require(a && a->raster==4 && a->color[0]==4,"true per-image 4x fallback");
        a = ResolveAttachmentSampleCounts(r, std::uint8_t{8}, false);
        require(!a,"cannot silently resample depth or submit mismatched attachments");
        a = ResolveAttachmentSampleCounts(r, std::uint8_t{8}, true);
        require(a && a->raster==8 && a->depth==8 && a->color[0]==4,
                "AMD mixed samples retain actual counts and use max raster");
        r[0]={8,0xd}; r[3]={8,0x7};
        a=ResolveAttachmentSampleCounts(r,std::nullopt,false);
        require(a && a->color[0]==4 && a->color[3]==4 && a->raster==4,
                "MRT common exact mask, including sparse slots");
        r[0]={8,0x9}; r[3]={4,0x5};
        a=ResolveAttachmentSampleCounts(r,std::nullopt,false);
        require(a && a->raster==1,"non-contiguous capability intersection");
        r={}; r[0]={1,1};
        a=ResolveAttachmentSampleCounts(r,std::uint8_t{1},false);
        require(a && a->raster==1 && a->color[0]==1,"single-sample anchor unchanged");
        r={};
        a=ResolveAttachmentSampleCounts(r,std::uint8_t{8},false);
        require(a && a->raster==8 && a->depth==8,"depth-only uses exact depth count");
        a=ResolveAttachmentSampleCounts(r,std::nullopt,false);
        require(a && a->raster==1,"empty pass defaults to one sample");
        r[0]={8,0};
        require(!ResolveAttachmentSampleCounts(r,std::nullopt,false),"empty support rejected");
        // Exhaust valid sparse masks for two color attachments. Every chosen
        // count must be supported by BOTH images and at most either request.
        for (unsigned x=1; x<128; x+=2) for (unsigned y=1; y<128; y+=2) {
            for (unsigned q=1; q<=64; q*=2) {
                r={}; r[0]={std::uint8_t(q),x}; r[4]={std::uint8_t(q),y};
                a=ResolveAttachmentSampleCounts(r,std::nullopt,false);
                require(a && a->raster<=q && (x&a->raster) && (y&a->raster),
                        "exhaustive exact-mask legality");
                require(a->color[0]==a->raster && a->color[4]==a->raster,
                        "all standard attachments match pipeline raster samples");
            }
        }
        std::cout << "attachment sample checks passed (28672 mask combinations)\n";
        return 0;
    } catch (const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}
'''

class AttachmentSampleExecutionTests(unittest.TestCase):
    def test_exact_image_capabilities_drive_pipeline_and_attachment_counts(self):
        command,env,msvc=compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-attachment-samples-') as tmp:
            path=Path(tmp); cpp=path/'samples.cpp'
            binary=path/('samples.exe' if os.name=='nt' else 'samples')
            cpp.write_text(SOURCE,encoding='utf-8')
            include=str(ROOT/'funnel-arm/src')
            flags=[str(cpp),f'/I{include}',f'/Fe:{binary}'] if msvc else [str(cpp),'-I',include,'-o',str(binary)]
            build=subprocess.run(command+flags,cwd=tmp,env=env,capture_output=True,text=True,timeout=60)
            self.assertEqual(build.returncode,0,build.stdout+'\n'+build.stderr)
            result=subprocess.run([str(binary)],cwd=tmp,env=env,capture_output=True,text=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stdout+'\n'+result.stderr)
            self.assertIn('attachment sample checks passed',result.stdout)

if __name__=='__main__': unittest.main()
