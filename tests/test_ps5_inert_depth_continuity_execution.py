from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT=Path(__file__).resolve().parents[1]
class InertDepthContinuity(unittest.TestCase):
    execute=support.ExactSnapshotRetry.execute
    def test_existing_omission_is_default_and_retention_requires_full_valid_state(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+
            (ROOT/'src/executor/ps5_desktop/agc_depth_attachment.h').as_posix()+'"\n'+r'''
#include <cassert>
#include <unordered_map>
using namespace Lsx4::Ps5Desktop;
int main(){std::unordered_map<uint32_t,uint32_t> cx{
 {0,0},{2,0},{5,0x05140500},{7,0x0437077f},{0x10,0xa0000183},
 {0x11,0x20000181},{0x12,0x05135600},{0x13,0x0513dd00},
 {0x14,0x05135600},{0x15,0x0513dd00},{0x200,0x72},
 {0x10b,0x30},{0x10c,0x0080ff80},{0x10d,0x0080ff80},{0x205,0x240}};
 auto regs=[&]{return ReadAgcDepthRegisters([&](uint32_t r){return cx.contains(r)?cx.at(r):0u;},[&](uint32_t r){return cx.contains(r);});};
 AgcDepthAttachment d;
 assert(!DecodeAgcDepthAttachment(regs(),d)&&!d.active&&!d.depth_test);
 assert(!PreserveInertAgcDepthAttachment(false,regs(),1920,1080,d)&&!d.active);
 assert(!PreserveInertAgcDepthAttachment(true,regs(),960,540,d)&&!d.active);
 assert(PreserveInertAgcDepthAttachment(true,regs(),1920,1080,d));
 assert(d.active&&d.depth_test&&d.depth_compare==7&&!d.depth_write&&!d.stencil_test);
 assert(d.depth_address==0x513560000&&d.stencil_address==0x513dd0000&&d.htile_address==0x514050000);
 assert(d.width==1920&&d.height==1080&&d.depth_format==3&&d.depth_tile==24);
 assert(!PreserveInertAgcDepthAttachment(true,regs(),1920,1080,d)); // Never rewrites active semantics.
 for(unsigned compare=0;compare<7;++compare){cx[0x200]=2|(compare<<4);d={};
  assert(!DecodeAgcDepthAttachment(regs(),d)&&d.active&&d.depth_compare==compare);
  assert(!PreserveInertAgcDepthAttachment(true,regs(),1920,1080,d)&&d.depth_compare==compare);
 }
 cx[0x200]=0x72;
 // Unsupported UNUSED state must remain omitted, not become a new rejection.
 for(auto field:{7u,0x12u,0x14u,0x205u}){auto original=cx[field];cx.erase(field);d={};
  assert(!DecodeAgcDepthAttachment(regs(),d)&&!d.active);
  assert(!PreserveInertAgcDepthAttachment(true,regs(),1920,1080,d)&&!d.active);cx[field]=original;}
 cx[0x14]++;d={};assert(!DecodeAgcDepthAttachment(regs(),d));
 assert(!PreserveInertAgcDepthAttachment(true,regs(),1920,1080,d)&&!d.active);cx[0x14]--;
 cx[0x10]|=4;d={};assert(!DecodeAgcDepthAttachment(regs(),d));
 assert(!PreserveInertAgcDepthAttachment(true,regs(),1920,1080,d)&&!d.active);
}
''')
    def test_restart_scope_and_all_original_alias_extent_checks_stay_after_selection(self):
        text=support.block((ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text(),'bool ExecuteVulkanGen5Graphics(')
        start=text.index('static const bool keep_inert_depth')
        chosen=text.index('PreserveInertAgcDepthAttachment(',start)
        self.assertIn('diag-ps5-reference-combat-flow-scoped',text[start:chosen])
        self.assertIn('diag-ps5-inert-depth-continuity-scoped',text[start:chosen])
        before=text[:start];self.assertGreater(before.rfind('#if defined(LSX4_PS5_DESKTOP_PATH)'),before.rfind('#endif'))
        self.assertLess(text.index('DecodeAgcDepthAttachment('),chosen)
        for check in ('color-metadata-depth-alias','depth-raster-extent','dormant-depth-owner-transition'):
            self.assertGreater(text.index(check),chosen)
        self.assertIn('if (depth_attachment.active)',text[chosen:])

    def test_optional_noop_stencil_matches_reference_bound_attachment_policy(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+
            (ROOT/'src/executor/ps5_desktop/agc_depth_attachment.h').as_posix()+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 AgcDepthRegisters r;r.present=(1u<<23)-1u;r.reference_complete=true;
 r.words[2]=0x05140500;r.words[3]=(1079u<<16)|1919u;
 r.words[8]=0xa0000183;r.words[9]=0x20000181;
 r.words[10]=r.words[12]=0x05135600;r.words[11]=r.words[13]=0x0513dd00;
 r.words[19]=0x701;r.words[21]=0x240;r.reference={0x0080ff80,0x0080ff80};
 AgcDepthAttachment d;
 assert(!DecodeAgcDepthAttachment(r,d)&&!d.active);
 assert(!PreserveInertAgcDepthAttachment(true,r,1920,1080,d)); // Original default unchanged.
 assert(PreserveInertAgcDepthAttachment(true,r,1920,1080,d,true));
 assert(d.active&&!d.depth_test&&!d.depth_write&&!d.stencil_test);
 // Every compare/mask/operation combination still goes through the original
 // decoder. Active tests/writes are never weakened to this continuity route.
 for(unsigned compare=0;compare<8;++compare)for(unsigned mask:{0u,255u})for(unsigned op:{0u,1u}){
   r.words[19]=1u|(compare<<8);r.words[20]=op;
   r.reference.fill(128u|(255u<<8)|(mask<<16));d={};
   assert(!DecodeAgcDepthAttachment(r,d));
   const bool inert=compare==7u&&(!mask||!op);
   assert(PreserveInertAgcDepthAttachment(true,r,1920,1080,d,true)==inert);
 }
 r.words[19]=0x701;r.words[20]=0;r.reference.fill(0x0080ff80);
 for(unsigned bit:{0u,1u,3u,19u}){
   auto saved=r;r.present&=~(1u<<bit);d={};
   assert(!PreserveInertAgcDepthAttachment(true,r,1920,1080,d,true));r=saved;
 }
 d={};assert(!PreserveInertAgcDepthAttachment(false,r,1920,1080,d,true));
 assert(!PreserveInertAgcDepthAttachment(true,r,960,540,d,true));
 r.words[19]=0;d={};assert(!PreserveInertAgcDepthAttachment(true,r,1920,1080,d,true));
 r.words[19]=0x701;r.words[9]&=~1u;d={};
 assert(!PreserveInertAgcDepthAttachment(true,r,1920,1080,d,true));
}
''')

if __name__=='__main__':unittest.main()
