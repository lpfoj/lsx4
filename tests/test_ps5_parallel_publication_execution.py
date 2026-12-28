"""Real canonical job and joined parallel plan, plus the original shared pool."""
import unittest
from tests import test_ps5_queued_output_execution as queued
from tests import test_exact_snapshot_retry_execution as extract


class ParallelPublication(unittest.TestCase):
    execute=queued.QueuedOutput.execute

    def test_actual_shared_pool_reserved_shares_join_and_second_caller_falls_back(self):
        header=(queued.BASE/'ps5_parallel_work.h').read_text()
        cls=extract.block(header,'class Ps5ParallelWork {')+';'
        self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <functional>
#include <mutex>
#include <set>
#include <thread>
#include <vector>
#include <cassert>
int access(const char*,int){return -1;} // Explicit unavailable legacy marker seam.
constexpr int F_OK=0;
namespace Lsx4::Ps5Desktop {
'''+cls+r'''
}
int main(){using namespace Lsx4::Ps5Desktop;auto&pool=Ps5ParallelWork::Instance();
 Ps5ParallelWork::SelectTitleParallelPolicy(true);assert(Ps5ParallelWork::ReservedSharesEnabled());
 std::array<std::atomic<unsigned>,1024> touched{};std::mutex mutex;std::set<std::thread::id> threads;
 pool.For(1024,4,64,[&](unsigned begin,unsigned end){assert(begin%64==0&&end%64==0);
  {std::lock_guard lock{mutex};threads.insert(std::this_thread::get_id());}
  for(unsigned i=begin;i<end;++i)++touched[i];});
 assert(threads.size()==4);for(auto&v:touched)assert(v==1);
 std::atomic<unsigned> entered{},finished{};std::atomic<bool>release{};
 std::thread first([&]{pool.For(1024,4,64,[&](unsigned,unsigned){++entered;while(!release)std::this_thread::yield();});++finished;});
 auto limit=std::chrono::steady_clock::now()+std::chrono::seconds(5);
 while(entered!=4){assert(std::chrono::steady_clock::now()<limit);std::this_thread::yield();}
 unsigned fallback_calls{};pool.For(1024,4,64,[&](unsigned first,unsigned last){assert(first==0&&last==1024);++fallback_calls;});
 assert(fallback_calls==1&&!finished);release=true;first.join();assert(finished==1);
 Ps5ParallelWork::SelectTitleParallelPolicy(false);assert(!Ps5ParallelWork::ReservedSharesEnabled());
}
''')

    def test_actual_queued_job_joins_all_retired_source_rows_before_canonical_write(self):
        cpp=queued.QueuedOutput().fixture()+r'''
using namespace Lsx4::Ps5Desktop;
std::atomic<unsigned>split_calls{},shares{};
void Split(unsigned count,unsigned granule,void*ctx,void(*body)(void*,unsigned,unsigned)){
 ++split_calls;const auto units=(count+granule-1)/granule;const auto parts=std::min(4u,units);
 std::array<std::thread,3> workers;
 const auto work=[&](unsigned part){const auto first=units*part/parts*granule;
  const auto last=std::min(count,units*(part+1)/parts*granule);body(ctx,first,last);++shares;};
 for(unsigned i=1;i<parts;++i)workers[i-1]=std::thread(work,i);
 work(0);for(unsigned i=1;i<parts;++i)workers[i-1].join();
}
struct BigSource final:Gen5QueuedOutputSource {
 std::shared_ptr<Q>producer;std::vector<uint8_t>data;
 size_t LinearBytes()const noexcept override{return data.size();}
 size_t OwnedBytes()const noexcept override{return sizeof(*this)+data.capacity()+producer->OwnedBytes();}
 bool ConsumeAfterRetirement(void*c,Consumer consume)noexcept override{return producer->AwaitRetirement()&&consume(c,data);}
};
struct BigCanonical {
 Gate::Range range;mutable std::vector<uint8_t>memory;unsigned reads{};mutable unsigned writes{};
 const Gate::Range&Range()const{return range;}
 bool Read(std::span<uint8_t>dst)const noexcept {assert(dst.size()==memory.size());std::memcpy(dst.data(),memory.data(),dst.size());return true;}
 bool Write(std::span<const uint8_t>src)const noexcept{assert(shares==4);++writes;std::memcpy(memory.data(),src.data(),src.size());return true;}
};
using BigJob=Gen5QueuedOutputJob<Coordinator,BigCanonical>;
size_t storage(unsigned width,unsigned height,unsigned bytes){auto bits=std::countr_zero(65536u/bytes);
 auto bx=1u<<((bits+1u)/2u),by=1u<<(bits/2u);return size_t((width+bx-1)/bx)*((height+by-1)/by)*65536u;}
int main(){for(auto shape:{std::array<unsigned,2>{27,4},{24,4},{24,1}}){
 const auto [mode,element]=shape;constexpr unsigned width=1920,height=1080;
 auto count=storage(width,height,element);auto plan=Plan::Create({mode,width,height,element,count,size_t(width)*height*element});assert(plan);
 auto canonical=std::make_shared<BigCanonical>();canonical->range={A,count,0,71};canonical->memory.resize(count);
 for(size_t i=0;i<count;++i)canonical->memory[i]=uint8_t(i*13u+(i>>16));
 auto waiter=std::make_shared<Waiter>();auto preparation=Q::Prepare(waiter);auto source=std::make_shared<BigSource>();
 source->producer=preparation.Producer();source->data.resize(plan->Geometry().linear_bytes);
 for(size_t i=0;i<source->data.size();++i)source->data[i]=uint8_t(i*31u+0x79);
 auto expected=canonical->memory;plan->ApplyAdmitted(source->data,expected);
 auto job=BigJob::Create(plan,canonical,source,Split);assert(job&&job->OwnedBytes()==BigJob::EstimateOwnedBytes(*plan,*source));
 Model model;Coordinator coordinator;assert(coordinator.Start(&model,Model::Protect,64u*1024u*1024u));
 std::array<Gate::View,1>inventory{{{A,count,0,71,3,false}}};
 auto ticket=coordinator.Prepare(canonical->range,inventory,4096,job);assert(ticket);preparation.Accept();
 split_calls=shares=0;bool observed{};std::thread observer([&]{observed=coordinator.HandleCpuFault(A,false);});
 until([&]{return waiter->entered.load();});assert(!split_calls&&!canonical->writes);
 waiter->release=true;observer.join();assert(observed&&split_calls==1&&shares==4&&canonical->writes==1);
 assert(canonical->memory==expected&&coordinator.StopAfterGuestQuiescence());
}}
'''
        self.execute(cpp)

    def test_pool_preparation_failure_keeps_original_serial_callback(self):
        source=(queued.BASE/'vulkan_presenter.cpp').read_text()
        block=extract.block(source,'Gen5CanonicalImageUpdate::Split PrepareGen5CanonicalPublicationSplit(')
        self.execute('#include "'+(queued.BASE/'gen5_canonical_image_update.h').as_posix()+'"\n#include <cassert>\n'+r'''
using namespace Lsx4::Ps5Desktop;
struct Ps5ParallelWork{static inline bool fail{};static inline unsigned calls{};
 static int Instance(){++calls;if(fail)throw std::bad_alloc();return 1;}};
void Gen5CanonicalUpdateSplit(unsigned,unsigned,void*,void(*)(void*,unsigned,unsigned)){}
'''+block+r'''
int main(){assert(!PrepareGen5CanonicalPublicationSplit(false)&&!Ps5ParallelWork::calls);
 Ps5ParallelWork::fail=true;assert(!PrepareGen5CanonicalPublicationSplit(true)&&Ps5ParallelWork::calls==1);
 Ps5ParallelWork::fail=false;assert(PrepareGen5CanonicalPublicationSplit(true)==Gen5CanonicalUpdateSplit&&Ps5ParallelWork::calls==2);}
''')


if __name__=='__main__': unittest.main()
