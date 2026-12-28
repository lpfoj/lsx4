"""Execute the exact version/instruction-guarded The Order 1.00 resolution port."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class OrderResolutionPatch(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_production_plan_accepts_only_exact_image_and_supported_targets(self):
        header = (ROOT/'funnel-arm/src/common/order_resolution_patch.h').read_text()
        self.execute(header.replace('#pragma once', '') + r'''
#include <cassert>
#include <vector>
int main() {
 using namespace MemoryPatcher;
 std::vector<uint8_t> image(OrderResolutionOffset+OrderResolutionOriginal.size());
 std::copy(OrderAspectOriginal.begin(),OrderAspectOriginal.end(),image.begin()+OrderAspectOffset);
 std::copy(OrderResolutionOriginal.begin(),OrderResolutionOriginal.end(),image.begin()+OrderResolutionOffset);
 auto original=image;
 auto make=[&](unsigned w,unsigned h){return PrepareOrderResolutionPatch("CUSA00785","01.00","01.00",image,w,h);};
 auto p=make(1280,720); assert(p);
 size_t changed=0;
 for(size_t i=0;i<p->size();++i) {if((*p)[i]!=OrderResolutionOriginal[i]){++changed;assert(i==2);}}
 assert(changed==1 && (*p)[2]==0x75 && (*p)[3]==0x41 && image==original);
 auto q=make(1600,900); assert(q);
 for(size_t i=0;i<q->size();++i) if((*q)[i]!=OrderResolutionOriginal[i])
   assert(i==2 || (i>=10 && i<14) || (i>=20 && i<24));
 assert((*q)[10]==0x40 && (*q)[11]==6 && (*q)[20]==0x84 && (*q)[21]==3);
 assert(!make(960,540) && !make(1920,1080) && !make(0,0));
 assert(!PrepareOrderResolutionPatch("CUSA01715","01.00","01.00",image,1280,720));
 assert(!PrepareOrderResolutionPatch("CUSA00785","01.02","01.00",image,1280,720));
 assert(!PrepareOrderResolutionPatch("CUSA00785","01.00","01.02",image,1280,720));
 assert(!PrepareOrderResolutionPatch("CUSA00785","01.00","",image,1280,720));
 assert(!PrepareOrderResolutionPatch("CUSA00785","01.00","01.00",{},1280,720));
 image.pop_back(); assert(!make(1280,720)); image=original;
 for(size_t i=0;i<OrderResolutionOriginal.size();++i) {
   image[OrderResolutionOffset+i]^=0x80; assert(!make(1280,720)); image=original;
 }
 image[OrderAspectOffset+9]^=1; assert(!make(1280,720)); image=original;
 std::copy(p->begin(),p->end(),image.begin()+OrderResolutionOffset);
 assert(make(1280,720)); assert(!make(1600,900));
 std::copy(q->begin(),q->end(),image.begin()+OrderResolutionOffset);
 assert(make(1600,900)); assert(!make(1280,720));
}
''')

    def test_is_explicit_ps4_opt_in_and_one_guarded_write(self):
        source = (ROOT/'funnel-arm/src/common/memory_patcher.cpp').read_text()
        begin = source.index('    const bool order_720 =')
        end = source.index('#endif', begin)
        block = source[begin:end]
        self.assertTrue(source[:begin].rstrip().endswith(
            '#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)'))
        self.assertEqual(block.count('Common::TitleScopedOptimizationMarkerEnabled('),2)
        self.assertIn('order_720 != order_900 && g_eboot_address != 0',block)
        self.assertEqual(block.count('ExecutorWriteSimplePatch('),1)
        self.assertIn('patch && ExecutorWriteSimplePatch(',block)
        presets=(ROOT/'funnel-arm/src/common/title_scoped_optimization_marker.h').read_text()
        self.assertNotIn('run-enable-order-resolution',presets)


if __name__ == '__main__':
    unittest.main()
