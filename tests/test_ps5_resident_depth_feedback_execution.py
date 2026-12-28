"""Actual pending-publication -> immutable feedback preflight, not FPS acceptance."""
import unittest
from tests import test_ps5_queued_whole_flow_execution as whole
from tests import test_exact_snapshot_retry_execution as extract

BASE=whole.BASE


class ResidentDepthFeedback(unittest.TestCase):
    execute=whole.WholeQueuedFlow.execute

    def test_original_whole_publication_precedes_exact_feedback_snapshots_and_all_refusals_keep_old_route(self):
        source=(BASE/'vulkan_presenter.cpp').read_text()
        body=extract.block(source,'if (!defer_depth_ok && presenter.resident_depth_feedback && !presenter.render_capture &&')
        self.assertLess(body.index('ReleaseGen5PendingColorsLocked('),body.index('FindSampledPlane('))
        cpp=whole.WholeQueuedFlow().fixture()
        presenter=extract.block(cpp,'struct Presenter {')
        cpp=cpp.replace(presenter,presenter[:-1]+r'''
 bool depth_upload_diagnostic{};
 struct {bool selected{};bool Selects(uint64_t,uint64_t){return selected;}}gpu_validation_scope;
}''',1)
        cpp+='\n#include "'+(BASE/'gen5_resident_depth_feedback.h').as_posix()+'"\n'
        cpp+='\n#include "'+(BASE/'gen5_queued_depth_sample.h').as_posix()+'"\n'+r'''
using Gen5QueuedGraphicsImagePin=Gen5QueuedGraphicsImageCache::Pin;
unsigned scenario{},releases{},input_checks{};
void ReleaseGen5PendingColorsLocked(Presenter&p,VulkanGen5ReadBytes r,VulkanGen5WriteBytes w,void*c,bool carry,void*,bool queue){
 assert(!carry&&queue&&!input_checks);++releases;
 assert(TryQueueGen5PendingOutputs(p,r,w,c)==Gen5DeferOutputResult::Protected);observer.join();}
struct Format{VkFormat vulkan=VK_FORMAT_R32_SFLOAT;unsigned element_bytes=4,block_width=1,block_height=1;};
Format GetGen5GuestFormat(unsigned,bool){Format f;if(scenario==14)f.vulkan=VK_FORMAT_R8G8B8A8_UNORM;return f;}
Format GetGen5DepthSampledFormat(unsigned){return {};}
bool checked_input(void*,const Gen5ProtectedOutputTicket&){++input_checks;assert(releases==1);return scenario!=15;}
bool feedback(Presenter&presenter,const Gen5PendingColors&prior){
 bool defer_depth_ok=false;
 std::vector<Gen5QueuedGraphicsImagePin>depth_feedback_inputs;
 auto submitted_read_bytes=read;auto submitted_write_bytes=write;void*submitted_memory_context=nullptr;
 struct {uint64_t vertex_shader_address=1,pixel_shader_address=2;bool native_raster_domain=true;}draw;
 struct {bool active=true;uint64_t depth_address{},stencil_address{},htile_address{};}depth_attachment;
 auto&d=depth_attachment;d.depth_address=prior.depth_addresses[0];d.stencil_address=prior.depth_addresses[1];d.htile_address=prior.htile_address;
 unsigned render_width=prior.width,render_height=prior.height;
 struct Binding{uint64_t guest_address{};unsigned type=9,depth=1,width{},height{},tile_mode{},format{};
  bool read=true,written{},atomic{},depth_compare{};};
 struct {std::vector<Binding>images;}pixel_program;
 Binding b;b.guest_address=d.depth_address;b.width=render_width;b.height=render_height;b.tile_mode=prior.depth_tiles[0];
 if(scenario==1)presenter.resident_depth_feedback=false;
 if(scenario==2)presenter.render_capture=true;if(scenario==3)presenter.depth_upload_diagnostic=true;
 if(scenario==4)draw.native_raster_domain=false;if(scenario==5)presenter.gpu_validation_scope.selected=true;
 if(scenario==6)b.guest_address=d.htile_address;if(scenario==7)b.type=10;if(scenario==8)b.depth=2;
 if(scenario==9)b.read=false;if(scenario==10)b.written=true;if(scenario==11)b.atomic=true;
 if(scenario==12)++b.width;if(scenario==13)++b.tile_mode;
 pixel_program.images.push_back(b);
 if(scenario==16){auto bad=b;bad.guest_address=d.htile_address;pixel_program.images.push_back(bad);}
 validate_hook=checked_input;
 auto reject=[](const char*){return false;};
'''+body+r'''
 if(scenario==0){assert(defer_depth_ok&&releases==1&&input_checks==1&&depth_feedback_inputs.size()==1);}
 else assert(!defer_depth_ok);
 if(scenario>=1&&scenario<=5)assert(!releases&&!input_checks);
 return defer_depth_ok;
}
int main(){for(scenario=0;scenario<=16;++scenario){
 Presenter p;Gen5PrivateOutputMappings maps;initialize(p,maps);auto prior=g_pending_colors;
 p.resident_depth_planes=p.resident_depth_feedback=true;p.queued_depth_sample=true;
 enqueue(p,200);enqueue(p,201);releases=input_checks=0;downloads=0;
 gate_result=Gen5DeferOutputResult::Protected;native_result=VK_SUCCESS;early_observer=false;
 assert(feedback(p,prior)==(scenario==0));
 if(!releases){p.render_capture=false;validate_hook=validate_every;
  assert(TryQueueGen5PendingOutputs(p,read,write,nullptr)==Gen5DeferOutputResult::Protected);observer.join();}
 // Native publication remains real; NONE of the feedback plane selections
 // downloaded depth. Only fixture's explicit COLOR observer downloads once.
 assert(downloads==1);
 assert(RetireQueuedGen5BeforeBoundary(p));
 for(auto&weak:p.queued_independent_readbacks)if(auto s=weak.lock()){
  (void)s->FreezeForDeviceClose();assert(s->NativeObjectsClosed());}
 held_sources.clear();p.queued_sampled_images.ClearLookup();p.queued_depth_images.ClearLookup();p.resident_depth.Clear();
 DropGen5PendingColorsLocked(p);expected_producer.reset();assert(!owners&&!inflight);
 g_pending_colors={};g_pending_color_producers={};g_pending_depth_producers={};
}}
'''
        self.execute(cpp)


if __name__=='__main__':unittest.main()
