"""Execute lazy-download jobs with the actual protected owner and publisher."""
from pathlib import Path
import unittest
from tests import test_ps5_gpu_output_authority_execution as authority

ROOT = Path(__file__).resolve().parents[1]

class DeferredOutputJob(unittest.TestCase):
    execute = authority.GpuOutputAuthority.execute

    def test_borrowed_retired_source_preserves_padding_without_intermediate_linear_copy(self):
        self.execute(self.fixture() + r'''
struct BorrowSource final:Lsx4::Ps5Desktop::Gen5DeferredOutputSource {
 std::array<uint8_t,1088>data;unsigned consumes{},copies{};bool success=true,bad_size=false;
 size_t LinearBytes()const noexcept override{return data.size();}
 size_t OwnedBytes()const noexcept override{return sizeof(*this);}
 bool SupportsRetiredBorrow()const noexcept override{return true;}
 bool ReadRetired(std::span<uint8_t>)noexcept override{++copies;assert(false);return false;}
 bool ConsumeRetired(void*context,Consumer consumer)noexcept override{
  ++consumes;if(!success)return false;
  return consumer(context,std::span<const uint8_t>(data).first(bad_size?1087:1088));
 }
};
int main(){
 for(unsigned scenario=0;scenario<3;++scenario){
  Model m;Coordinator c;assert(c.Start(&m,Model::Protect,1<<20));
  std::array<uint8_t,4096>memory;memory.fill(0xa7);unsigned reads{},writes{},downloads{};
  auto io=std::make_shared<Canonical>();io->memory=&memory;io->reads=&reads;io->writes=&writes;
  auto plan=Plan::Create({0,17,16,4,4096,1088});assert(plan);
  auto source=std::make_shared<BorrowSource>();source->data.fill(0x39);
  source->success=scenario!=1;source->bad_size=scenario==2;
  auto job=Actual::Create(true,plan,io,source);assert(job);
  auto original=std::make_shared<Source>();original->downloads=&downloads;original->charged=source->OwnedBytes();
  auto copied=Actual::Create(true,plan,io,original);assert(copied);
  assert(copied->OwnedBytes()==job->OwnedBytes()+1088); // No second linear allocation.
  auto ticket=c.Prepare(io->range,views,4096,job);assert(ticket&&!source->consumes);
  const auto result=c.ObserveVirtual(A+1,1);
  assert(result==(scenario==0)&&source->consumes==1&&!source->copies&&!downloads);
  if(scenario==0){
   assert(reads==1&&writes==1);
   for(unsigned y=0;y<16;++y)for(unsigned x=0;x<256;++x)assert(memory[y*256+x]==(x<68?0x39:0xa7));
   assert(c.StopAfterGuestQuiescence());
  }else{
   assert(!reads&&!writes);for(auto v:memory)assert(v==0xa7);
   assert(!c.StopAfterGuestQuiescence());assert(c.AbandonAfterGuestQuiescence());
  }
 }
}
''')

    def fixture(self):
        return authority.GpuOutputAuthority().coordinator_source() + '\n#include "' + (
            ROOT/'src/executor/ps5_desktop/gen5_deferred_output_job.h').as_posix() + '"\n' + r'''
struct Canonical {
 Gate::Range range{A,4096,0,71};std::array<uint8_t,4096>*memory;unsigned*reads;unsigned*writes;
 const Gate::Range&Range()const noexcept{return range;}
 bool Read(std::span<uint8_t>v)const noexcept{++*reads;std::copy(memory->begin(),memory->end(),v.begin());return true;}
 bool Write(std::span<const uint8_t>v)const noexcept{++*writes;std::copy(v.begin(),v.end(),memory->begin());return true;}
};
struct Source final:Lsx4::Ps5Desktop::Gen5DeferredOutputSource {
 unsigned*downloads;uint8_t value;bool success=true;size_t charged=1088;
 size_t LinearBytes()const noexcept override{return 1088;}
 size_t OwnedBytes()const noexcept override{return charged;}
 bool ReadRetired(std::span<uint8_t>out)noexcept override{
  ++*downloads;assert(out.size()==1088);if(!success)return false;
  std::fill(out.begin(),out.end(),value);return true;
 }
};
using Actual=Lsx4::Ps5Desktop::Gen5DeferredOutputJob<Coordinator,Canonical>;
using Plan=Lsx4::Ps5Desktop::Gen5CanonicalImageUpdate;
'''

    def test_unobserved_replacement_downloads_only_latest_complete_producer(self):
        self.execute(self.fixture() + r'''
int main(){Model m;Coordinator c;assert(c.Start(&m,Model::Protect,1<<20));
 std::array<uint8_t,4096>memory;memory.fill(0xa7);unsigned reads{},writes{},downloads{};
 auto io=std::make_shared<Canonical>();io->memory=&memory;io->reads=&reads;io->writes=&writes;
 auto plan=Plan::Create({0,17,16,4,4096,1088});assert(plan);
 Coordinator::Ticket old;
 for(unsigned n=0;n<30;++n){auto source=std::make_shared<Source>();source->downloads=&downloads;source->value=n+71;
  assert(!Actual::Create(false,plan,io,source));assert(!Actual::Create(true,plan,{},source));
  auto job=Actual::Create(true,plan,io,source);assert(job);
  auto current=c.Prepare(io->range,views,4096,job);assert(current&&c.IsGpuOwned(current));
  if(old)assert(!c.IsGpuOwned(old));old=current;
  assert(!downloads&&!reads&&!writes);
 }
 assert(c.ObserveVirtual(B+17,1));assert(downloads==1&&reads==1&&writes==1);
 for(unsigned y=0;y<16;++y)for(unsigned x=0;x<256;++x)assert(memory[y*256+x]==(x<68?100:0xa7));
 assert(c.StopAfterGuestQuiescence());
}
''')

    def test_failed_download_keeps_canonical_inaccessible_and_no_partial_write(self):
        self.execute(self.fixture() + r'''
int main(){Model m;Coordinator c;assert(c.Start(&m,Model::Protect,1<<20));
 std::array<uint8_t,4096>memory;memory.fill(0xa7);unsigned reads{},writes{},downloads{};
 auto io=std::make_shared<Canonical>();io->memory=&memory;io->reads=&reads;io->writes=&writes;
 auto plan=Plan::Create({0,17,16,4,4096,1088});
 auto source=std::make_shared<Source>();source->downloads=&downloads;source->success=false;
 auto ticket=c.Prepare(io->range,views,4096,Actual::Create(true,plan,io,source));assert(ticket);
 assert(!c.ObserveVirtual(A+1,1));assert(downloads==1&&!reads&&!writes);
 for(auto v:memory)assert(v==0xa7);
 assert(!c.StopAfterGuestQuiescence());assert(c.AbandonAfterGuestQuiescence());
 source->charged=SIZE_MAX;assert(!Actual::Create(true,plan,io,source));
 source->charged=0;assert(!Actual::Create(true,plan,io,source));
}
''')

if __name__ == '__main__':
    unittest.main()
