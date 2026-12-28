from pathlib import Path
import unittest
from tests import test_ps5_tile_pass_batch_execution as tile

ROOT=Path(__file__).resolve().parents[1]
PREAMBLE=tile.PREAMBLE+'\n#include "gen5_tile_group_audit.h"\n'

class TileGroupAudit(unittest.TestCase):
    execute=tile.TilePassBatch.execute
    def test_actual_boundaries_and_original_precedence(self):
        self.execute(r'''
int main(){Gen5TilePassDraw a{},b{};
 for(auto* d:{&a,&b}){d->secondary=h<VkCommandBuffer>(1);d->standalone=h<VkCommandBuffer>(2);
  d->pass=h<VkRenderPass>(3);d->framebuffer=h<VkFramebuffer>(4);d->width=960;d->height=540;}
 const std::array logical{h<VkCommandBuffer>(10),h<VkCommandBuffer>(11)};
 unsigned lookups=0;auto resolve=[&](auto command)->const Gen5TilePassDraw*{
  ++lookups;return command==logical[0]?&a:&b;};
 Gen5TileGroupAudit audit;
 assert(!audit.Observe(false,a,logical,1,resolve).selected&&!audit.groups&&!lookups);
 auto o=audit.Observe(true,a,logical,2,resolve);assert(o.selected&&o.reason==0);
 b.key[7]=5;o=audit.Observe(true,a,logical,1,resolve);
 assert(o.reason==3&&o.difference==7&&o.before==0&&o.after==5&&o.next_known&&o.next_ready);
 b.shader_order_prefix=true;o=audit.Observe(true,a,logical,1,resolve);assert(o.reason==2&&o.difference==7);
 b.secondary={};o=audit.Observe(true,a,logical,1,resolve);
 assert(o.reason==1&&o.next_known&&!o.next_ready&&!o.next_secondary&&o.next_standalone);
 assert(o.next_width==960&&o.next_height==540&&!o.next_lazy);
 auto unknown=[&](auto command)->const Gen5TilePassDraw*{return command==logical[0]?&a:nullptr;};
 o=audit.Observe(true,a,logical,1,unknown);
 assert(o.reason==1&&!o.next_known&&!o.next_ready&&!o.next_secondary&&!o.next_standalone);
 b.secondary=h<VkCommandBuffer>(1);b.shader_order_prefix=false;b.key=a.key;
 assert(audit.Observe(true,a,logical,0,resolve).reason==5);
 std::array<VkCommandBuffer,Gen5DeferredDrawLimit+1> full;full.fill(logical[1]);full[0]=logical[0];
 assert(audit.Observe(true,a,full,Gen5DeferredDrawLimit,resolve).reason==4);
 while(audit.groups<audit.Limit)audit.Observe(true,a,logical,2,resolve);
 auto before=lookups;assert(!audit.Observe(true,a,logical,1,resolve).selected&&lookups==before);
 assert(audit.groups==audit.Limit&&a.key==b.key);
}
''',PREAMBLE)
    def test_observer_runs_only_after_successful_group_recording(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        start=text.index('Gen5TilePassExpansion ExpandGen5DrawCommands(')
        observe=text.index('presenter.tile_group_audit.Observe(',start)


        self.assertLess(text.index('const bool recorded=RecordGen5TilePass(',start),observe)
        self.assertLess(text.index('if (!recorded)',start),observe)
        self.assertLess(text.index('++presenter.tile_batch_groups;',start),observe)
        self.assertIn('g_ps5_stage_accounting.eligible.load',text[start:observe])
        self.assertIn('g_ps5_stage_accounting.accounting.MayBegin()',text[start:observe])
        tail=text[observe:text.index('if (first.immutable_depth)',observe)]
        self.assertNotIn('vkQueueSubmit',tail)
        self.assertNotIn('MakeGen5TilePassKey',tail)
        self.assertNotIn('read_bytes(',tail)

if __name__=='__main__':unittest.main()
