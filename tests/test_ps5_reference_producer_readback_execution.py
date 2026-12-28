"""Keep actual reference-bundle demand selection after rejected Vivo R56 trial."""
import unittest
from tests import test_ps5_queued_whole_flow_execution as whole


class ReferenceDemandReadback(unittest.TestCase):
    execute=whole.WholeQueuedFlow.execute

    def test_reference_bundle_and_default_both_preserve_demand_transfer_selection(self):
        fixture=whole.WholeQueuedFlow().fixture()
        fixture=fixture.replace('bool activated{},closed{},batch{},recorded{};',
            'bool activated{},closed{},batch{},recorded{};'
            'static inline unsigned batched{},demanded{},records{};',1)
        fixture=fixture.replace('assert(!batch||!demand);',
            'assert(!batch||!demand);batched+=batch;demanded+=demand;',1)
        fixture=fixture.replace('recorded=true;return true;',
            'recorded=true;++records;return true;',1)
        self.execute(fixture+r'''
int main(){for(bool reference:{false,true}){
 Presenter p;Gen5PrivateOutputMappings maps;initialize(p,maps);
 p.resident_attachment_flow=p.queued_depth_binding=p.queued_color_input_copy=true;
 p.reference_combat_flow=reference;
 ModelReadback::batched=ModelReadback::demanded=ModelReadback::records=0;
 gate_result=Gen5DeferOutputResult::Protected;native_result=VK_SUCCESS;early_observer=true;
 enqueue(p,200);enqueue(p,201);
 auto result=TryQueueGen5PendingOutputs(p,read,write,nullptr);
 if(observer.joinable())observer.join();
 assert(result==Gen5DeferOutputResult::Protected&&commits==1&&native_submits==1);
 assert(downloads==1&&observer_done&&preparations==10);
 assert(!ModelReadback::batched&&ModelReadback::demanded==10u);
 assert(!ModelReadback::records);
 assert(RetireQueuedGen5BeforeBoundary(p)&&!p.queued_draw_count&&!owners);
 for(auto&weak:p.queued_independent_readbacks)if(auto source=weak.lock())
  (void)source->FreezeForDeviceClose();
 held_sources.clear();p.queued_sampled_images.ClearLookup();p.queued_depth_images.ClearLookup();
 DropGen5PendingColorsLocked(p);expected_producer.reset();
 assert(!owners&&!inflight);g_pending_colors={};g_pending_color_producers={};g_pending_depth_producers={};
 submitted_order.clear();drain_results.clear();drain_index=0;
}}
''')


if __name__=='__main__':unittest.main()
