"""Execute the presenter's actual deferred memory admission, without a device.

Credits describe live allocation owners, never guest content validity. The queue
owns every credited pin until its existing whole-queue retirement boundary.
"""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]


class SharedBatchBudget(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def fixture(self):
        text = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        body = support.block(text[text.index('    std::size_t deferred_bytes{};'):],
                             '    if (deferred_submission) {')
        return r'''
#define LSX4_PS5_DESKTOP_PATH 1
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <memory>
#include <vector>
''' + '#include "' + (ROOT/'src/executor/ps5_desktop/gen5_deferred_draw_admission.h').as_posix() + r'''"
using namespace Lsx4::Ps5Desktop;
constexpr int VK_SUCCESS=0;
struct Gen5GraphicsReadonlyBuffers {static constexpr size_t MaxOwners=64;};
struct Buffer {size_t allocation_bytes{};std::shared_ptr<const void> readonly_pin;};
struct ImageOwner {size_t allocation{},source{};unsigned handle=7;
 size_t AllocationBytes()const{return allocation;}
 size_t SourceBytes()const{return source;}};
struct LinearOwner {Buffer resource;size_t source{};unsigned handle=7;
 size_t SourceBytes()const{return source;}
 const Buffer&ResourceValue()const{return resource;}};
using ImagePin=std::shared_ptr<const ImageOwner>;
using LinearPin=std::shared_ptr<const LinearOwner>;
struct Image {ImagePin shared_pin;LinearPin linear_upload_pin;
 size_t allocation_bytes{},guest_size{};bool retained_source{};Buffer linear_upload_buffer;};
struct Gen5DeferredDrawResources {
 std::vector<ImagePin>shared_sampled_pins;std::vector<LinearPin>linear_upload_pins;
 std::vector<std::shared_ptr<const void>> readonly_buffer_pins;
};
struct Presenter {std::vector<Gen5DeferredDrawResources>deferred_draws;
 size_t deferred_draw_bytes{};unsigned drain_calls{},accepted_prefix{};int drain_result{};
};
int DrainGen5DeferredDraws(Presenter&p){++p.drain_calls;
 if(p.drain_result)return p.drain_result;
 p.deferred_draws.clear();p.deferred_draw_bytes=0;p.accepted_prefix=0;return 0;}
ImagePin image(size_t allocation,size_t source){return std::make_shared<ImageOwner>(ImageOwner{allocation,source});}
LinearPin linear(size_t allocation,size_t source){return std::make_shared<LinearOwner>(LinearOwner{{allocation},source});}
struct Fixture {
 Presenter presenter;std::vector<Image>images;
 std::vector<Buffer>vertex_buffers,pixel_buffers,fetch_buffers,pixel_addresses;
 Buffer staging,vertex_flattened,vertex_user_data,pixel_flattened,pixel_user_data,index_buffer;
 struct Job{Buffer source;};std::vector<Job>gpu_detile_jobs;
 size_t deferred_bytes{};bool deferred_submission=true;unsigned fails{};
 int fail(const char*,int result){++fails;return result;}
 int measure(){int result{};
''' + body + r'''
 return 0;}
 void enqueue(){assert(deferred_submission);
  Gen5DeferredDrawResources draw;for(auto&i:images){
   if(i.shared_pin)draw.shared_sampled_pins.push_back(i.shared_pin);
  if(i.linear_upload_pin)draw.linear_upload_pins.push_back(i.linear_upload_pin);}
  for(auto* list:{&vertex_buffers,&pixel_buffers,&fetch_buffers,&pixel_addresses})
   for(auto& b:*list)if(b.readonly_pin)draw.readonly_buffer_pins.push_back(b.readonly_pin);
  presenter.deferred_draws.push_back(std::move(draw));presenter.deferred_draw_bytes+=deferred_bytes;}
};
'''

    def test_unique_owners_private_bytes_and_accepted_prefix(self):
        self.execute(self.fixture() + r'''
int main(){
 Fixture f;auto gpu=image(4096,8192);auto cpu=linear(16384,32768);
 f.images={{gpu,cpu},{gpu,cpu}};f.images[0].allocation_bytes=4096;
 assert(!f.measure()&&f.deferred_bytes==61440);f.enqueue();
 assert(!f.measure()&&f.deferred_bytes==0&&!f.presenter.drain_calls);
 // An accepted but not retired prefix still holds every owner/credit.
 f.presenter.accepted_prefix=1;
 assert(!f.measure()&&f.deferred_bytes==0&&!f.presenter.drain_calls);
 // Matching fake handles/key/contents are NOT memory ownership identity.
 auto other=image(4096,8192);assert(other->handle==gpu->handle);
 f.images.push_back({other,{}});assert(!f.measure()&&f.deferred_bytes==12288);
 auto other_cpu=linear(16384,32768);f.images.push_back({{},other_cpu});
 assert(!f.measure()&&f.deferred_bytes==61440);
 // All exclusive allocations, snapshots and staging are charged every time.
 f.images.push_back({{},{},17,19,true,{23}});
 f.vertex_buffers={{29}};f.pixel_buffers={{31}};f.fetch_buffers={{37}};f.pixel_addresses={{41}};
 f.staging={43};f.vertex_flattened={47};f.vertex_user_data={53};
 f.pixel_flattened={59};f.pixel_user_data={61};f.index_buffer={67};f.gpu_detile_jobs={{{71}}};
 assert(!f.measure()&&f.deferred_bytes==61440+17+19+23+29+31+37+41+43+47+53+59+61+67+71);
 // No ABA: the queue retains a strong reference even when lookup/current drops it.
 std::weak_ptr<const ImageOwner> old=gpu;gpu.reset();f.images.clear();assert(!old.expired());
 assert(!DrainGen5DeferredDraws(f.presenter));assert(old.expired());
}
''')

    def test_capacity_retirement_recharge_and_failure(self):
        self.execute(self.fixture() + r'''
int main(){
 constexpr size_t M=1024*1024;
 Fixture f;auto gpu=image(32*M,32*M);f.images={{gpu,{}}};
 for(unsigned i=0;i<16;++i){assert(!f.measure());assert(f.deferred_bytes==(i?0:64*M));f.enqueue();}
 assert(f.presenter.deferred_draws.size()==16&&f.presenter.deferred_draw_bytes==64*M);
 // Count16 still drains even though the current draw introduces zero new bytes.
 assert(!f.measure()&&f.presenter.drain_calls==1&&f.deferred_bytes==64*M);
 assert(f.presenter.deferred_draws.empty());f.enqueue();
 f.vertex_buffers={{65*M}};
 // Fits by itself before drain due to old credit, exceeds cap after recharging.
 assert(!f.measure()&&!f.deferred_submission&&f.presenter.drain_calls==2);
 assert(f.deferred_bytes<=Gen5DeferredDrawBytes&&f.presenter.deferred_draws.empty());
 Fixture fail;fail.images={{gpu,{}}};assert(!fail.measure());fail.enqueue();
 fail.vertex_buffers={{65*M}};fail.presenter.drain_result=-4;
 assert(fail.measure()==-4&&fail.fails==1&&fail.presenter.drain_calls==1);
 assert(fail.presenter.deferred_draws.size()==1&&fail.presenter.deferred_draw_bytes==64*M);
 assert(fail.presenter.deferred_draws[0].shared_sampled_pins[0]==gpu);
 // Exact cap is allowed; the next exclusive byte causes retirement and recharge.
 Fixture edge;edge.images={{image(64*M,64*M),{}}};assert(!edge.measure()&&edge.deferred_submission);
 assert(edge.deferred_bytes==128*M);edge.enqueue();edge.staging={1};
 assert(!edge.measure()&&!edge.deferred_submission&&edge.presenter.drain_calls==1);
}
''')

    def test_readonly_buffer_pins_are_charged_once_and_recharged_after_drain(self):
        self.execute(self.fixture() + r'''
int main(){
 Fixture f;auto owner=std::make_shared<int>(1);
 f.vertex_buffers={{4096,owner},{4096,owner}};f.pixel_buffers={{4096,owner}};
 assert(!f.measure()&&f.deferred_bytes==4096);f.enqueue();
 assert(!f.measure()&&!f.deferred_bytes);f.enqueue();
 f.presenter.accepted_prefix=1;assert(!f.measure()&&!f.deferred_bytes);
 assert(!DrainGen5DeferredDraws(f.presenter));assert(!f.measure()&&f.deferred_bytes==4096);
 auto other=std::make_shared<int>(1);f.pixel_buffers.push_back({4096,other});
 assert(!f.measure()&&f.deferred_bytes==8192);
}
''')

    def test_overflow_and_disabled_route(self):
        self.execute(self.fixture() + r'''
int main(){
 const size_t values[]={0,1,Gen5DeferredDrawBytes-1,Gen5DeferredDrawBytes,
  Gen5DeferredDrawBytes+1,SIZE_MAX};
 for(size_t a:values)for(size_t b:values){Fixture f;f.images={{image(a,b),{}}};
  assert(!f.measure());bool fits=a<=Gen5DeferredDrawBytes&&b<=Gen5DeferredDrawBytes-a;
  assert(f.deferred_submission==fits&&f.deferred_bytes<=Gen5DeferredDrawBytes);
  if(fits)assert(f.deferred_bytes==a+b);assert(!f.presenter.drain_calls);}
 Fixture off;off.deferred_submission=false;off.images={{image(SIZE_MAX,SIZE_MAX),{}}};
 assert(!off.measure()&&!off.deferred_submission&&!off.deferred_bytes&&!off.presenter.drain_calls);
}
''')


if __name__ == '__main__':
    unittest.main()
