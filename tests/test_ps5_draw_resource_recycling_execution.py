"""Run actual recycling policy/adapters, including accepted-prefix failure isolation."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp'
HEADER = ROOT/'src/executor/ps5_desktop/gen5_retired_descriptor_cache.h'


class DrawResourceRecycling(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_complete_publisher_recycling_on_preserves_all_existing_fault_oracles(self):
        from tests import test_ps5_joint_publication_wiring_execution as joint
        captured=[]
        fixture=joint.JointPublicationWiring()
        fixture.execute=captured.append
        fixture.test_real_publisher_joint_off_setup_faults_wait_errors_depth_htile_and_oracles()
        cpp=captured[0].replace('p.joint_publication_diagnostic=mode!=40;',
            'p.joint_publication_diagnostic=mode!=40;p.draw_resource_recycling=true;')
        joint.JointPublicationWiring().execute(cpp)

    def test_complete_publisher_reuses_allocations_but_rewrites_fresh_output(self):
        from tests import test_ps5_joint_publication_wiring_execution as joint
        cpp=joint.JointPublicationWiring().publisher_fixture()
        joint.JointPublicationWiring().execute(cpp+r'''
int main(){
 Presenter p;p.wait_semaphores=timeline_wait;p.pending_retile_diagnostic=false;
 p.joint_publication_diagnostic=false;p.draw_resource_recycling=true;
 expected_owners=0;mode=41;
 auto&pending=g_pending_colors;pending.active=true;pending.device=p.device;
 pending.mask=1;pending.width=640;pending.height=360;
 auto&c=pending.slots[0];c.address=1000;c.image=H<VkImage>(100);c.tile=27;c.element_bytes=4;
 c.linear_size=640*360*4;c.guest_size=Gen5GuestImageStorageBytes(640,360,27,4);
 linear_color.resize(c.linear_size);fresh_color.resize(c.guest_size);
 for(unsigned frame=0;frame<12;++frame){
  pending.dirty=true;
  for(size_t i=0;i<linear_color.size();++i)linear_color[i]=uint8_t(i*31u+frame*17u);
  for(size_t i=0;i<fresh_color.size();++i)fresh_color[i]=uint8_t(i*5u+frame*3u);
  bool witness=false;assert(PublishGen5PendingColorsLocked(p,read,write,nullptr,&witness));
  assert(witness&&!inflight&&!pending.dirty&&pending.publishes==frame+1);
  auto expected=fresh_color;assert(TransformGen5GuestImage(false,linear_color,expected,27,640,360,4,true));
  assert(published_color==expected); // Fresh active data AND current padding.
  assert(creates==1&&allocates==1&&maps==1&&cb_creates==1&&fence_creates==1);
  assert(p.retired_graphics_commands.Count()==1&&p.retired_publication_buffers.Count()==1);
  assert(p.retired_graphics_commands.stats.hits==frame);
 }
 p.retired_graphics_commands.Clear(DestroyGen5RetiredCommands);
 p.retired_publication_buffers.Clear([&](auto&b){DestroyGen5PublicationBuffer(p,b);});
 assert(p.retired_graphics_commands.Count()==0&&p.retired_publication_buffers.Count()==0);
}
''')

    def test_exact_descriptor_shape_generation_reset_and_complete_retirement(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+HEADER.as_posix()+'"\n'+r'''
#include <cassert>
#include <set>
using namespace Lsx4::Ps5Desktop;
using Cache=Gen5RetiredDescriptorCache<unsigned,unsigned>;
int main(){
 Cache cache;Cache::Shape shape{2,{4,3,2,7}};unsigned deaths=0,resets=0;
 auto destroy=[&](auto& r){assert(r.device==1&&r.pool);++deaths;r={};};
 auto reset=[&](const auto& r){assert(r.device==1&&r.pool);++resets;return true;};
 const Gen5CommandRetirementProof good{true,true,true,false,false};
 for(unsigned bits=0;bits<32;++bits){Cache::Resource r{1,9,3,shape};
  Gen5CommandRetirementProof proof{bool(bits&1),bool(bits&2),bool(bits&4),!bool(bits&8),!bool(bits&16)};
  assert(cache.Return(true,1u,9,r,proof,destroy)==(bits==31));
  if(bits==31){assert(!r.pool);cache.Clear(destroy);}else assert(r.pool==3);
 }
 assert(deaths==1&&cache.stats.returns==1);
 Cache::Resource r{1,9,40,shape};assert(cache.Return(true,1u,9,r,good,destroy));
 Cache::Resource out;
 assert(!cache.Take(false,1u,9,false,shape,out,reset,destroy));
 assert(!cache.Take(true,1u,9,true,shape,out,reset,destroy));
 assert(!cache.Take(true,2u,9,false,shape,out,reset,destroy));
 assert(!cache.Take(true,1u,10,false,shape,out,reset,destroy));
 for(unsigned field=0;field<5;++field){auto other=shape;if(field==4)--other.sets;else ++other.counts[field];
  assert(!cache.Take(true,1u,9,false,other,out,reset,destroy));}
 assert(!resets&&cache.Count()==1);
 assert(cache.Take(true,1u,9,false,shape,out,reset,destroy)&&out.pool==40&&resets==1);
 assert(!cache.Take(true,1u,9,false,shape,out,reset,destroy));
 // A returned allocation has no old descriptor authority: reset every use.
 for(unsigned n=0;n<2048;++n){assert(cache.Return(true,1u,9,out,good,destroy));
  assert(cache.Take(true,1u,9,false,shape,out,reset,destroy)&&out.pool==40);}
 assert(resets==2049);assert(cache.Return(true,1u,9,out,good,destroy));
 assert(!cache.Take(true,1u,9,false,shape,out,[](auto&){return false;},destroy));
 assert(!out.pool&&cache.Count()==0&&cache.stats.reset_failures==1&&deaths==2);
 for(unsigned n=1;n<=100;++n){Cache::Resource next{1,9,n,shape};
  assert(cache.Return(true,1u,9,next,good,destroy));assert(cache.Count()<=64);}
 cache.Clear(destroy);assert(cache.Count()==0&&deaths==102);
 for(auto invalid:{Cache::Shape{},Cache::Shape{3,{1,0,0,0}},Cache::Shape{1,{1025,0,0,0}},
      Cache::Shape{1,{1024,1,0,0}},Cache::Shape{1,{0,0,0,0}}})assert(!invalid.Valid());
}
''')

    def test_actual_deferred_owner_transfer_and_success_failure_release(self):
        source=SRC.read_text()
        clear=support.block(source,'void ClearGen5DeferredDrawsAfterRetirement(Presenter& presenter) {')
        recycle=support.block(clear,'if (draw.recycle_draw_resources) {')
        graphics=support.block(source,'bool ExecuteVulkanGen5Graphics(')
        transfer=graphics[graphics.index('owned.descriptor_pools = {descriptor_pool, gpu_detile_pool, color_retile_pool};'):
                          graphics.index('if (pipeline_bundle) {',graphics.index('owned.descriptor_pools ='))]
        transfer=transfer[:transfer.rfind('#if')]
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+HEADER.as_posix()+'"\n'+r'''
#include <cassert>
#include <set>
using namespace Lsx4::Ps5Desktop;
using Gen5RetiredDescriptors=Gen5RetiredDescriptorCache<unsigned,unsigned>;
using CmdCache=Gen5RetiredCommandCache<unsigned,unsigned,unsigned,unsigned,32>;
constexpr unsigned VK_NULL_HANDLE=0;
struct Presenter{bool permanently_failed{};CmdCache commands;Gen5RetiredDescriptors descriptors;};
struct Draw{bool recycle_draw_resources{},submitted{},shared_retired_success{};
 unsigned commands_device{},commands_pool{},command_buffer{},fence{};
 Gen5RetiredDescriptors::Resource recycling_descriptors;
 std::array<unsigned,3> descriptor_pools{};};
std::set<unsigned> busy;unsigned destroyed=0;
void ReleaseGen5GraphicsCommands(Presenter& p,bool enabled,unsigned device,unsigned pool,
 unsigned& command,unsigned& fence,const Gen5CommandRetirementProof& proof){
 CmdCache::Resource r{device,pool,std::exchange(command,0),std::exchange(fence,0)};
 auto destroy=[](auto& r){assert(!busy.contains(r.command_buffer));++destroyed;r={};};
 if(!p.commands.Return(enabled,1u,2u,r,proof,destroy))destroy(r);
}
void ReleaseGen5GraphicsDescriptors(Presenter& p,bool enabled,Gen5RetiredDescriptors::Resource& r,
 const Gen5CommandRetirementProof& proof){
 auto destroy=[](auto& r){assert(!busy.contains(r.pool));++destroyed;r={};};
 if(!p.descriptors.Return(enabled,1u,7,r,proof,destroy))destroy(r);
}
void release(Presenter& presenter,Draw& draw){
''' + recycle + r'''
}
int main(){
 Presenter presenter;Draw owned;
 unsigned descriptor_pool=10,gpu_detile_pool=11,color_retile_pool=12;
 bool recycle_draw_resources=true;unsigned commands_owner_device=1,commands_owner_pool=2;
 unsigned descriptor_owner_generation=7;
 Gen5RetiredDescriptors::Shape descriptor_pool_shape{2,{4,0,4,6}};
''' + transfer + r'''
 assert(!descriptor_pool&&!gpu_detile_pool&&!color_retile_pool);
 assert(owned.recycling_descriptors.pool==10&&!owned.descriptor_pools[0]);
 assert(owned.descriptor_pools[1]==11&&owned.descriptor_pools[2]==12);
 owned.command_buffer=20;owned.fence=30;owned.submitted=true;
 busy.insert(10);busy.insert(20);
 // No release while accepted prefix is busy. The existing queue drain owns it.
 assert(presenter.commands.Count()==0&&presenter.descriptors.Count()==0);
 busy.clear();owned.shared_retired_success=true;release(presenter,owned);
 assert(!owned.command_buffer&&!owned.fence&&!owned.recycling_descriptors.pool);
 assert(presenter.commands.Count()==1&&presenter.descriptors.Count()==1&&!destroyed);
 // Rejected/unsubmitted tails and retired errors destroy, never enter caches.
 for(unsigned mode=0;mode<3;++mode){Draw bad;bad.recycle_draw_resources=true;
  bad.commands_device=1;bad.commands_pool=2;bad.command_buffer=40;bad.fence=50;
  bad.recycling_descriptors={1,7,60,descriptor_pool_shape};
  bad.submitted=mode!=0;bad.shared_retired_success=mode==2;
  presenter.permanently_failed=mode==2;release(presenter,bad);
  assert(presenter.commands.Count()==1&&presenter.descriptors.Count()==1);}
 assert(destroyed==6);
 auto dc=[](auto& r){r={};};presenter.commands.Clear(dc);presenter.descriptors.Clear(dc);
}
''')

    def test_actual_publication_buffer_adapter_never_reuses_contents_or_unretired_owner(self):
        source=SRC.read_text()
        functions='\n'.join(support.block(source,name) for name in (
            'void DestroyGen5PublicationBuffer(', 'bool TakeGen5PublicationBuffer(',
            'void ReleaseGen5PublicationBuffer('))
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+HEADER.as_posix()+'"\n'+r'''
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;using VkBufferUsageFlags=unsigned;
using Gen5HostBufferKey=std::array<uint64_t,3>;
struct Gen5ReusableHostBuffer {unsigned buffer{},memory{};void* map{};
 size_t capacity{},allocation_bytes{};unsigned usage{};};
struct Presenter {bool draw_resource_recycling=true,permanently_failed=false;unsigned device=1;
 Gen5RetiredResourcePool<Gen5HostBufferKey,Gen5ReusableHostBuffer> retired_publication_buffers{4096,16};};
unsigned destroyed=0;
void vkUnmapMemory(unsigned d,unsigned m){assert(d==1&&m);}
void vkDestroyBuffer(unsigned d,unsigned b,void*){assert(d==1&&b);++destroyed;}
void vkFreeMemory(unsigned d,unsigned m,void*){assert(d==1&&m);}
''' + functions + r'''
int main(){Presenter p;std::array<unsigned char,1024> contents{};
 Gen5ReusableHostBuffer a{1,2,contents.data(),1024,2048,2},out;
 ReleaseGen5PublicationBuffer(p,a,false);assert(!a.buffer&&destroyed==1);
 assert(!TakeGen5PublicationBuffer(p,1024,2,4096,out));
 a={3,4,contents.data(),1024,2048,2};contents.fill(55);
 ReleaseGen5PublicationBuffer(p,a,true);assert(!a.buffer&&destroyed==1);
 assert(!TakeGen5PublicationBuffer(p,1024,2,2047,out)); // ACTUAL allocation charge.
 assert(!TakeGen5PublicationBuffer(p,512,2,4096,out));
 assert(!TakeGen5PublicationBuffer(p,1024,3,4096,out));
 assert(TakeGen5PublicationBuffer(p,1024,2,2048,out)&&out.buffer==3);
 assert(contents[0]==55); // Allocation reuse deliberately grants no valid content.
 contents.fill(99);ReleaseGen5PublicationBuffer(p,out,true);
 assert(TakeGen5PublicationBuffer(p,1024,2,2048,out)&&contents[0]==99);
 p.permanently_failed=true;ReleaseGen5PublicationBuffer(p,out,true);
 assert(destroyed==2&&p.retired_publication_buffers.Count()==0);
}
''')

    def test_wiring_order_preserves_fresh_bytes_retirement_and_default_scope(self):
        source=SRC.read_text()
        publish=support.block(source,'bool PublishGen5PendingColorsLocked(')
        self.assertLess(publish.index('publication_recycle_success = published && result == VK_SUCCESS;'),
                        publish.index('release();', publish.index('const bool had_retile_jobs')))
        self.assertIn('read_bytes(memory_context, color.address, tiled.data(), tiled.size())',publish)
        self.assertIn('write_bytes(memory_context, color.address, tiled.data(), tiled.size())',publish)
        self.assertIn('Gen5JointPublicationExtraBytes',publish)
        clear=support.block(source,'void ClearGen5DeferredDrawsAfterRetirement(Presenter& presenter) {')
        self.assertLess(clear.index('vkQueueWaitIdle('),clear.index('if (draw.recycle_draw_resources)'))
        destroy=support.block(source,'void DestroyPresenter(')
        for needle in ('retired_graphics_descriptors.Clear','retired_publication_buffers.Clear'):
            self.assertLess(destroy.index('WaitForPresenterDeviceRetirement'),destroy.index(needle))
            self.assertLess(destroy.index(needle),destroy.index('vkDestroyDevice'))
        graphics=support.block(source,'bool ExecuteVulkanGen5Graphics(')
        self.assertIn('vkAllocateDescriptorSets(',graphics)
        self.assertIn('vkUpdateDescriptorSets(',graphics)
        self.assertIn('Ps5TitleScopedDiagnosticEnabled("diag-ps5-draw-resource-recycling-scoped")',source)


        baseline=Path('C:/Users/Litesav/AppData/Local/Temp/lsx4-codex-aaa-builds-20261014/sons-private-page-write-owner-20261017/source-frozen/vulkan_presenter.cpp')
        compiler,env,msvc=support.compiler_command();tokens=[]
        with tempfile.TemporaryDirectory(prefix='lsx4-recycling-isolation-') as folder:
            cpp=Path(folder)/'compare.cpp'
            for path in (baseline,SRC):
                text=re.sub(r'^\s*#include[^\n]*','',path.read_text(),flags=re.M)
                cpp.write_text('#define __ANDROID__ 1\n'+text.replace('__LINE__','TEST_LINE'))
                result=subprocess.run(compiler+(['/EP',str(cpp)] if msvc else ['-E','-P',str(cpp)]),
                    cwd=folder,env=env,capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                tokens.append(re.findall(r'\w+|[^\s]',result.stdout))
        self.assertEqual(tokens[0],tokens[1])


if __name__=='__main__': unittest.main()
