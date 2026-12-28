"""Execute publication transactions and actual tile converter, old vs scratch."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class PublicationScratch(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_roundtrip_padding_freshness_failures_nesting_and_budget(self):
        source = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        helpers = '\n'.join(execution.block(source, name) for name in
                            ('bool GetGen5SwizzlePattern(', 'bool TransformGen5GuestImage('))
        headers = ('agc_video_scanout.h', 'gen5_publication_scratch.h')
        self.execute(''.join('#include "'+(ROOT/'src/executor/ps5_desktop'/h).as_posix()+'"\n'
                             for h in headers) + r'''
#include <algorithm>
#include <cassert>
#include <vector>
inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}
inline int __builtin_popcount(unsigned v){return std::popcount(v);}
using namespace Lsx4::Ps5Desktop;
''' + helpers + r'''
int main(){
 Gen5SnapshotScratch scratch(65536);
 unsigned cases=0;
 for(unsigned tile:{24u,27u})for(unsigned bytes:{1u,2u,4u,8u,16u}){
  const unsigned w=17,h=9;const size_t size=65536,ls=w*h*bytes;
  std::vector<uint8_t> guest(size),linear(ls),control,candidate;
  unsigned seed=79;for(auto& b:guest){seed=seed*1664525u+1013904223u;b=uint8_t(seed>>24);}
  if(!TransformGen5GuestImage(true,guest,linear,tile,w,h,bytes,true,0,false,false,false))continue;
  linear.front()^=0x4b;linear.back()^=0x97;
  for(unsigned repeat=0;repeat<3;++repeat){
   // Entire newly admitted bytes must be read even on an allocation reuse hit.
   guest.back()^=0x38;unsigned reads=0,writes=0;
   for(bool reuse:{false,true}){
    assert(Gen5PublishFreshRetiledBytes(scratch,size,reuse,
     [&](auto dst){++reads;assert(dst.size()==size);std::memcpy(dst.data(),guest.data(),size);return true;},
     [&](auto dst){return TransformGen5GuestImage(false,linear,dst,tile,w,h,bytes,true,0,false,false,false);},
     [&](auto src){++writes;(reuse?candidate:control).assign(src.begin(),src.end());return true;}));
   }
   assert(reads==2&&writes==2&&candidate==control);
   unsigned changed=0;for(size_t i=0;i<size;++i)changed+=candidate[i]!=guest[i];
   assert(changed==2); // Every non-texel byte survives unchanged.
   ++cases;
  }
 }
 assert(cases>=18&&scratch.RetainedBytes()==65536);
 for(bool reuse:{false,true})for(unsigned fail=0;fail<3;++fail){
  unsigned reads=0,transforms=0,writes=0;
  assert(!Gen5PublishFreshRetiledBytes(scratch,128,reuse,
   [&](auto dst){++reads;std::memset(dst.data(),0x39,fail==0?17:dst.size());return fail!=0;},
   [&](auto dst){++transforms;dst[0]=0x58;return fail!=1;},
   [&](auto src){++writes;assert(src[0]==0x58&&src.back()==0x39);return false;}));
  assert(reads==1&&transforms==unsigned(fail>0)&&writes==unsigned(fail>1));
 }
 // Nested publication cannot alias the outer private buffer, including failure.
 const void* outer=nullptr;
 assert(Gen5PublishFreshRetiledBytes(scratch,256,true,
  [&](auto dst){outer=dst.data();std::memset(dst.data(),0x73,dst.size());return true;},
  [&](auto dst){
   assert(Gen5PublishFreshRetiledBytes(scratch,128,true,
    [&](auto inner){assert(inner.data()!=outer);std::memset(inner.data(),0x51,inner.size());return true;},
    [](auto){return true;},[](auto src){assert(src.back()==0x51);return true;}));
   assert(dst[0]==0x73&&dst.back()==0x73);return true;},
  [](auto src){assert(src[0]==0x73&&src.back()==0x73);return true;}));
 // No retained allocation above the existing budget; no uninitialized publish.
 assert(Gen5PublishFreshRetiledBytes(scratch,65537,true,
  [](auto dst){std::memset(dst.data(),0x18,dst.size());return true;},
  [](auto){return true;},[](auto src){assert(src.back()==0x18);return true;}));
 assert(scratch.RetainedBytes()==0);
 for(bool reuse:{false,true}){
  unsigned calls=0;
  assert(Gen5PublishFreshRetiledBytes(scratch,0,reuse,
   [&](auto dst){assert(dst.empty());++calls;return true;},
   [&](auto dst){assert(dst.empty());++calls;return true;},
   [&](auto src){assert(src.empty());++calls;return true;}));
  assert(calls==3); // Preserve even the legacy zero-span callback contract.
  bool wrote=false;
  const std::vector<uint8_t> linear(16);
  assert(!Gen5PublishFreshRetiledBytes(scratch,128,reuse,
   [](auto dst){std::memset(dst.data(),0x45,dst.size());return true;},
   [&](auto dst){return TransformGen5GuestImage(false,linear,dst,999u,2,2,4,true,0,false,false,false);},
   [&](auto){wrote=true;return true;}));
  assert(!wrote); // Actual rejected converter cannot publish scratch bytes.
 }
 try {Gen5PublishFreshRetiledBytes(scratch,512,true,
  [](auto)->bool{throw 7;},[](auto){assert(false);return true;},[](auto){assert(false);return true;});assert(false);}
 catch(int e){assert(e==7);}assert(scratch.RetainedBytes()==512);
}
''')

    def test_production_retirement_and_color_depth_publication_order(self):
        source = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        body = execution.block(source, 'bool PublishGen5PendingColorsLocked(')
        self.assertIn('diag-ps5-publication-scratch-scoped', body)
        self.assertEqual(body.count('Gen5PublishFreshRetiledBytes('), 1)
        self.assertEqual(body.count('Gen5PublishFreshPendingRetiledBytes('), 1)
        self.assertLess(body.index('SubmitCommandBuffersAndRetire('), body.index('Gen5PublishFreshPendingRetiledBytes('))
        self.assertLess(body.index('Gen5PublishFreshPendingRetiledBytes('), body.index('Gen5PublishFreshRetiledBytes('))
        self.assertLess(body.index('Gen5PublishFreshRetiledBytes('), body.index('pending.htile_address && pending.htile_bytes'))
        self.assertLess(body.index('if (!published)'), body.index('pending.dirty = false'))
        self.assertIn('read_bytes(memory_context, color.address, tiled.data(), tiled.size())', body)
        self.assertIn('read_bytes(memory_context, pending.depth_addresses[plane], tiled.data(), tiled.size())', body)
        self.assertNotIn('Gen5PublishFreshRetiledBytes', (ROOT/'src/executor/native_runtime_api.cpp').read_text())


if __name__ == '__main__':
    unittest.main()
