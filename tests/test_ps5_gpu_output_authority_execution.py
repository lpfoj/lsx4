"""Host gates for the new, NOT YET RUNTIME-WIRED GPU-output access owner.

These tests are not GPU residency, performance, or Android signal acceptance.
Compilation intermediates are automatically removed, with no phone launches.
"""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
PREAMBLE = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "' + (
    ROOT/'src/executor/ps5_desktop/gen5_gpu_output_authority.h').as_posix() + '"\n' + r'''
#include <cassert>
#include <thread>
#include <chrono>
#include <vector>
using Gate=Lsx4::Ps5Desktop::Gen5GpuOutputAuthority;
using Phase=Gate::Phase;
constexpr uint64_t A=0x10000,B=0x30000;
const Gate::Range range{A,8192,0,71};
const std::array<Gate::View,2> views{{{A,16384,0,71,3,false},{B,16384,0,71,1,false}}};
struct Model {
 struct Operation{uint64_t address;size_t bytes;uint32_t rights;};
 std::array<Operation,512> operations{};unsigned count{},fail_at{};
 bool fail_restore{};std::atomic<unsigned> notifications{},waits{},wakes{};
 std::atomic<bool> hold_protect{},entered_protect{},release_protect{};
 static bool Protect(void* c,uint64_t a,size_t n,uint32_t p)noexcept{
  auto&m=*static_cast<Model*>(c);m.operations[m.count++]={a,n,p};
  if(!p&&m.hold_protect&&!m.entered_protect.exchange(true))
   while(!m.release_protect)std::this_thread::yield();
  return m.count!=m.fail_at&&!(p&&m.fail_restore);
 }
 static bool Notify(void*c)noexcept{++static_cast<Model*>(c)->notifications;return true;}
 static bool Wait(void*c,const std::atomic<Phase>*p,Phase old)noexcept{
  ++static_cast<Model*>(c)->waits;
  // Model only. Android must use an async-signal-safe compare-and-wait syscall.
  if(p->load()==old)std::this_thread::yield();return true;
 }
 static void Wake(void*c,const std::atomic<Phase>*)noexcept{++static_cast<Model*>(c)->wakes;}
 Gate::Backend Backend(){return {this,Protect,Notify,Wait,Wake};}
};
void ready(Gate&g,Model&m){assert(g.Arm(range,views,4096,m.Backend())==Gate::ArmResult::Ready);}
void await(Phase wanted,Gate&g){
 auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(3);
 while(g.State()!=wanted){assert(std::chrono::steady_clock::now()<deadline);std::this_thread::yield();}
}
'''


class GpuOutputAuthority(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_arm64_decoder_distinguishes_read_write_and_unknown_without_claiming_execute(self):
        header = (ROOT/'src/executor/ps5_desktop/arm64_write_fault.h').as_posix()
        self.execute(PREAMBLE + '\n#include "' + header + '"\n' + r'''
using namespace Lsx4::Ps5Desktop;
int main(){std::array<uint8_t,64> records{};
 for(unsigned ec=0;ec<64;++ec)for(unsigned write=0;write<2;++write){
  uint32_t magic=0x45535201,size=16;uint64_t esr=(uint64_t(ec)<<26)|(write?64:0);
  memcpy(records.data(),&magic,4);memcpy(records.data()+4,&size,4);memcpy(records.data()+8,&esr,8);
  const auto expected=(ec==0x24||ec==0x25)?(write?Arm64DataFault::Write:Arm64DataFault::Read):Arm64DataFault::Unknown;
  assert(DecodeArm64DataFault(records)==expected);
  for(unsigned n=0;n<16;++n)assert(DecodeArm64DataFault({records.data(),n})==Arm64DataFault::Unknown);
 }
 records.fill(0);assert(DecodeArm64DataFault(records)==Arm64DataFault::Unknown);
}
''')

    def coordinator_source(self):
        header = (ROOT/'src/executor/ps5_desktop/gen5_gpu_output_coordinator.h').as_posix()
        return PREAMBLE + '\n#include "' + header + '"\n' + r'''
#include <mutex>
#include <condition_variable>
struct Mailbox {
 using Protect=decltype(Gate::Backend::protect);
 std::mutex mutex;std::condition_variable cv;bool signalled{},opened{};
 void*context{};Protect protect{};
 bool Open(void*c,Protect p){if(opened||!p)return false;context=c;protect=p;opened=true;return true;}
 Gate::Backend Backend(){return {this,ProtectPages,Notify,Wait,Wake};}
 static bool ProtectPages(void*c,uint64_t a,size_t n,uint32_t p)noexcept{
  auto&m=*static_cast<Mailbox*>(c);return m.protect(m.context,a,n,p);}
 static bool Notify(void*c)noexcept{return static_cast<Mailbox*>(c)->NotifyCoordinator();}
 bool NotifyCoordinator()noexcept{std::lock_guard l{mutex};signalled=true;cv.notify_one();return opened;}
 bool WaitRequest()noexcept{std::unique_lock l{mutex};cv.wait(l,[&]{return signalled;});signalled=false;return opened;}
 static bool Wait(void*,const std::atomic<Phase>*p,Phase old)noexcept{
  if(p->load()==old)std::this_thread::yield();return true;}
 static void Wake(void*,const std::atomic<Phase>*)noexcept{}
 void CloseAfterGuestQuiescence(){assert(opened);opened=false;}
};
using Coordinator=Lsx4::Ps5Desktop::Gen5GpuOutputCoordinator<Mailbox,4>;
struct PublishJob:Coordinator::Job {
 std::atomic<unsigned>* publications{};
 std::atomic<unsigned>* destroyed{};
 bool fail{};
 std::size_t bytes{1024};
 ~PublishJob(){if(destroyed)++*destroyed;}
 size_t OwnedBytes()const noexcept override{return bytes;}
 bool Publish(Gate&g)noexcept override{return g.Materialize([&]()noexcept{
  ++*publications;return Gate::Publication{true,!fail};});}
};
auto job(std::atomic<unsigned>&n,bool fail=false){auto j=std::make_shared<PublishJob>();j->publications=&n;j->fail=fail;return j;}
'''

    def test_coordinator_publishes_without_observer_lock_and_reuses_exact_tickets(self):
        self.execute(self.coordinator_source() + r'''
int main(){Model model;Coordinator c;std::atomic<unsigned> published{},destroyed{};
 assert(c.Start(&model,Model::Protect,4096));assert(!c.Start(&model,Model::Protect,4096));
 std::mutex observer_lock;Coordinator::Ticket old;
 for(unsigned iteration=0;iteration<40;++iteration){
  auto work=job(published);work->destroyed=&destroyed;
  auto ticket=c.Prepare(range,views,4096,work);assert(ticket&&c.IsGpuOwned(ticket));work.reset();
  if(old)assert(!c.IsGpuOwned(old));old=ticket;
  // The worker cannot need a runtime-like mutex held by the CPU observer.
  std::thread cpu([&]{std::lock_guard l{observer_lock};assert(c.HandleCpuFault(iteration%2?A+9:B+9,iteration%2!=0));});
  cpu.join();assert(published==iteration+1&&!c.IsGpuOwned(ticket));
  // Another original-rights fault arriving late may retry after publication.
  assert(c.HandleCpuFault(A+1,true));assert(!c.HandleCpuFault(B+1,true));
 }
 assert(c.ObserveAll());assert(c.StopAfterGuestQuiescence());assert(destroyed==40&&c.OwnedBytes()==0);
 assert(c.Start(&model,Model::Protect,4096));assert(c.StopAfterGuestQuiescence());
}
''')

    def test_coordinator_budget_alias_overlap_explicit_observation_and_mapping_revocation(self):
        self.execute(self.coordinator_source() + r'''
int main(){Model model;Coordinator c;std::atomic<unsigned> published{};
 assert(c.Start(&model,Model::Protect,2048));auto first=c.Prepare(range,views,4096,job(published));assert(first);
 auto alias=range;alias.address=B;
 assert(!c.Prepare(alias,views,4096,job(published)));assert(c.IsGpuOwned(first)&&published==0);
 Gate::Range next{0x70000,8192,0,81};std::array<Gate::View,1> nv{{{next.address,16384,0,81,3,false}}};
 auto second=c.Prepare(next,nv,4096,job(published));assert(second&&c.OwnedBytes()==2048);
 auto huge=job(published);huge->bytes=2049;
 assert(!c.Prepare({0x90000,8192,0,91},nv,4096,huge));assert(published==0);
 assert(!c.RevokeReleasedVirtual(A,8192)); // Never revoke dirty data.
 {std::mutex runtime;std::lock_guard l{runtime};assert(c.ObserveVirtual(B,1));}
 assert(published==1&&!c.IsGpuOwned(first)&&c.IsGpuOwned(second));
 assert(c.RevokeReleasedVirtual(A,8192));assert(!c.HandleCpuFault(A+8,false));
 assert(c.ObserveAll());assert(published==2);assert(c.StopAfterGuestQuiescence());
}
''')

    def test_coordinator_failed_publication_poison_wakes_all_and_separates_fatal_teardown(self):
        self.execute(self.coordinator_source() + r'''
int main(){Model model;Coordinator c;std::atomic<unsigned> published{},destroyed{};
 assert(c.Start(&model,Model::Protect,4096));auto failed=job(published,true);failed->destroyed=&destroyed;
 auto first=c.Prepare(range,views,4096,failed);failed.reset();assert(first);
 Gate::Range next{0x70000,8192,0,81};std::array<Gate::View,1> nv{{{next.address,16384,0,81,3,false}}};
 assert(c.Prepare(next,nv,4096,job(published)));
 std::thread cpu([&]{assert(!c.HandleCpuFault(A+1,false));});cpu.join();
 assert(!c.ObserveAll()&&c.Failed());assert(!c.Prepare(range,views,4096,job(published)));
 assert(!c.StopAfterGuestQuiescence());assert(destroyed==0); // Failure is not success/reclamation.
 assert(c.AbandonAfterGuestQuiescence());assert(destroyed==1&&c.OwnedBytes()==0);
}
''')

    def test_actual_retired_job_owns_readback_and_publication_survives_source_recycling(self):
        header = (ROOT/'src/executor/ps5_desktop/gen5_retired_output_job.h').as_posix()
        self.execute(self.coordinator_source() + '\n#include "' + header + '"\n' + r'''
struct Canonical {
 Gate::Range range{A,4096,0,71};std::array<uint8_t,4096>*memory;
 const Gate::Range&Range()const noexcept{return range;}
 bool Read(std::span<uint8_t>v)const noexcept{std::copy(memory->begin(),memory->end(),v.begin());return true;}
 bool Write(std::span<const uint8_t>v)const noexcept{std::copy(v.begin(),v.end(),memory->begin());return true;}
};
using ActualJob=Lsx4::Ps5Desktop::Gen5RetiredOutputJob<Coordinator,Canonical>;
int main(){Model model;Coordinator c;assert(c.Start(&model,Model::Protect,32768));
 std::array<uint8_t,4096> memory;memory.fill(0xa7);
 std::array<uint8_t,1088> gpu;for(unsigned i=0;i<gpu.size();++i)gpu[i]=(uint8_t)(i*17);
 const auto expected=gpu;
 auto io=std::make_shared<Canonical>();io->memory=&memory;
 auto plan=Lsx4::Ps5Desktop::Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088});assert(plan);
 assert(!ActualJob::Capture(false,plan,io,gpu)); // Accepted/failed GPU work is not retirement.
 assert(!ActualJob::Capture(true,plan,{},gpu));
 auto owner=ActualJob::Capture(true,plan,io,gpu);assert(owner);
 auto ticket=c.Prepare(io->range,views,4096,owner);assert(ticket&&c.IsGpuOwned(ticket));
 owner.reset();io.reset();gpu.fill(0); // Actual job must NOT borrow the recycled renderer readback.
 std::thread observer([&]{assert(c.HandleCpuFault(A+7,false));});observer.join();
 for(unsigned y=0;y<16;++y)for(unsigned x=0;x<256;++x)
  assert(memory[y*256+x]==(x<68?expected[y*68+x]:0xa7));
 assert(c.StopAfterGuestQuiescence());
}
''')

    def test_complete_physical_alias_admission_and_unsupported_topology(self):
        self.execute(PREAMBLE + r'''
int main(){
 {Gate g;Model m;ready(g,m);assert(g.Aliases().size()==2&&m.count==2);
  assert(m.operations[0].address==A&&m.operations[0].bytes==8192&&m.operations[0].rights==0);
  assert(m.operations[1].address==B&&m.operations[1].bytes==8192&&m.operations[1].rights==0);
  assert(g.CancelUnsubmitted());assert(m.operations[2].rights==3&&m.operations[3].rights==1);}
 for(unsigned bad=0;bad<13;++bad){Gate g;Model m;auto v=views;auto r=range;
  size_t page=4096;
  switch(bad){
   case 0:r.address++;break;case 1:r.bytes=4097;break;case 2:r.physical++;break;
   case 3:r.physical_owner=0;break;case 4:r.bytes=UINT64_MAX;break;
   case 5:v[1].host_exposed=true;break;case 6:v[1].protection=5;break;
   case 7:v[1].address=A;break;case 8:v[0].physical_owner=88;break;
   case 9:v[1].bytes=UINT64_MAX;break;case 10:v[1].protection=8;break;
   case 11:page=8192;break;case 12:v[0].bytes=4096;break;
  }
  assert(g.Arm(r,v,page,m.Backend())==Gate::ArmResult::Refused);assert(m.count==0);
 }
 // Distinct physical allocation with the SAME numeric offset is not an alias.
 {Gate g;Model m;auto v=views;v[1].physical_owner=72;v[1].host_exposed=true;
  assert(g.Arm(range,v,4096,m.Backend())==Gate::ArmResult::Ready);assert(g.Aliases().size()==1);
  assert(g.CancelUnsubmitted());}
 // Partial alias intersections must protect only the intersecting full pages.
 {Gate g;Model m;auto v=views;v[1].physical=4096;
  assert(g.Arm(range,v,4096,m.Backend())==Gate::ArmResult::Ready);
  assert(g.Aliases()[1].address==B&&g.Aliases()[1].bytes==4096);assert(g.CancelUnsubmitted());}
 // No metadata changes or mprotect on alias-capacity refusal.
 {Gate g;Model m;std::array<Gate::View,65> v;
  for(unsigned i=0;i<v.size();++i)v[i]={A+uint64_t(i)*0x10000,8192,0,71,3,false};
  assert(g.Arm(range,v,4096,m.Backend())==Gate::ArmResult::Refused);assert(m.count==0);}
}
''')

    def test_replacement_never_restores_cpu_pages_and_waiting_observers_follow_new_producer(self):
        self.execute(PREAMBLE + r'''
int main(){for(bool explicit_observer:{false,true}){
 Gate g;Model m;ready(g,m);assert(g.Commit());
 assert(g.MatchesReplacementTopology(range,views,4096));
 auto wrong=views;wrong[1].protection=3;assert(!g.MatchesReplacementTopology(range,wrong,4096));
 wrong=views;wrong[1].host_exposed=true;assert(!g.MatchesReplacementTopology(range,wrong,4096));
 assert(!g.MatchesReplacementTopology(range,{views.data(),1},4096));
 assert(!g.MatchesReplacementTopology(range,views,8192));
 assert(g.BeginReplacement()&&!g.BeginReplacement());
 std::atomic<bool>returned{};std::thread cpu([&]{
  assert(explicit_observer?g.RequestPublicationAndWait():g.HandleCpuFault(B+1,false));returned=true;});
 await(Phase::ReplacementRequested,g);assert(!returned&&m.count==2&&m.notifications==0);
 assert(g.CommitReplacement());assert(g.State()==Phase::PublishRequested&&!returned&&m.count==2);
 assert(g.Materialize([&]()noexcept{assert(!returned);return Gate::Publication{true,true};}));
 cpu.join();assert(returned&&m.count==4&&g.State()==Phase::Released);
}}
''')

    def test_complete_retired_replacement_skips_old_pixels_preserves_padding_and_invalidates_ticket(self):
        header = (ROOT/'src/executor/ps5_desktop/gen5_retired_output_job.h').as_posix()
        self.execute(self.coordinator_source() + '\n#include "' + header + '"\n' + r'''
struct Canonical {
 Gate::Range range{A,4096,0,71};std::array<uint8_t,4096>*memory;
 unsigned*reads;unsigned*writes;
 const Gate::Range&Range()const noexcept{return range;}
 bool Read(std::span<uint8_t>v)const noexcept{++*reads;std::copy(memory->begin(),memory->end(),v.begin());return true;}
 bool Write(std::span<const uint8_t>v)const noexcept{++*writes;std::copy(v.begin(),v.end(),memory->begin());return true;}
};
using Actual=Lsx4::Ps5Desktop::Gen5RetiredOutputJob<Coordinator,Canonical>;
using Plan=Lsx4::Ps5Desktop::Gen5CanonicalImageUpdate;
int main(){Model m;Coordinator c;assert(c.Start(&m,Model::Protect,1<<20));
 std::array<uint8_t,4096>memory;memory.fill(0xa7);unsigned reads{},writes{};
 auto io=std::make_shared<Canonical>();io->memory=&memory;io->reads=&reads;io->writes=&writes;
 auto plan=Plan::Create({0,17,16,4,4096,1088});assert(plan);
 std::vector<uint8_t>gpu(1088,0x31);auto oldjob=Actual::Capture(true,plan,io,gpu);
 auto old=c.Prepare(io->range,views,4096,oldjob);assert(old);const auto protects=m.count;
 auto different=Plan::Create({0,18,16,4,4096,1152});std::vector<uint8_t>other(1152,0x52);
 assert(!c.Prepare(io->range,views,4096,Actual::Capture(true,different,io,other)));
 auto wrong=views;wrong[1].protection=3;
 assert(!c.Prepare(io->range,wrong,4096,Actual::Capture(true,plan,io,gpu)));
 assert(c.IsGpuOwned(old)&&!reads&&!writes&&m.count==protects);
 Coordinator::Ticket current=old;
 for(unsigned n=0;n<20;++n){gpu.assign(1088,uint8_t(n+71));
  auto fresh=c.Prepare(io->range,views,4096,Actual::Capture(true,plan,io,gpu));
  assert(fresh&&!c.IsGpuOwned(current)&&c.IsGpuOwned(fresh)&&!reads&&!writes&&m.count==protects);current=fresh;}
 assert(c.ObserveVirtual(B+1,1));assert(reads==1&&writes==1&&!c.IsGpuOwned(current));
 for(unsigned y=0;y<16;++y)for(unsigned x=0;x<256;++x)assert(memory[y*256+x]==(x<68?90:0xa7));
 assert(c.StopAfterGuestQuiescence());
}
''')

    def test_cpu_reads_and_writes_wait_for_both_real_retirement_and_complete_publication(self):
        self.execute(PREAMBLE + r'''
int main(){for(bool write:{false,true})for(unsigned failure=0;failure<3;++failure){
 Gate g;Model m;ready(g,m);assert(g.Commit());std::atomic<bool> returned{},handled{};
 std::thread cpu([&]{handled=g.HandleCpuFault(A+51,write);returned=true;});
 await(Phase::PublishRequested,g);
 // The CAS publishes the phase BEFORE Notify executes. Wait for that actual
 // notification rather than assuming another thread ran both instructions.
 const auto notified_by=std::chrono::steady_clock::now()+std::chrono::seconds(3);
 while(!m.notifications){assert(!returned&&std::chrono::steady_clock::now()<notified_by);std::this_thread::yield();}
 assert(!returned&&m.notifications==1);
 bool published=false;
 const bool ok=g.Materialize([&]()noexcept{
  assert(g.State()==Phase::Publishing&&!returned&&m.count==2);published=true;
  return Gate::Publication{failure!=1,failure!=2};
 });
 cpu.join();assert(published&&returned);assert(ok==(failure==0));assert(handled==(failure==0));
 assert(m.count==(failure?2:4));assert(g.State()==(failure?Phase::Failed:Phase::Released));
 if(failure){assert(!g.CanonicalReleased());assert(!g.CancelUnsubmitted());assert(!g.ResetAfterGuestQuiescence());}
 else assert(g.ResetAfterGuestQuiescence());
 }
 Gate g;Model m;ready(g,m);assert(g.Commit());
 assert(!g.HandleCpuFault(B,true)); // Originally read-only, not our fault.
 assert(!g.HandleCpuFault(A+0x9000,false));assert(m.notifications==0);
 assert(g.Materialize([]()noexcept{return Gate::Publication{true,true};}));
}
''')

    def test_fault_during_partial_protection_cancels_without_gpu_work_or_racing_restore(self):
        self.execute(PREAMBLE + r'''
int main(){Gate g;Model m;m.hold_protect=true;
 Gate::ArmResult armed{};std::atomic<bool> fault_done{};
 std::thread arm([&]{armed=g.Arm(range,views,4096,m.Backend());});
 while(!m.entered_protect)std::this_thread::yield();
 std::thread cpu([&]{assert(g.HandleCpuFault(A,false));fault_done=true;});
 await(Phase::ArmingCancelled,g);assert(!fault_done);assert(m.notifications==0);
 assert(!g.Materialize([]()noexcept{assert(false);return Gate::Publication{};}));
 m.release_protect=true;arm.join();cpu.join();
 assert(armed==Gate::ArmResult::Refused&&fault_done&&g.State()==Phase::Released);
 assert(m.count==4);assert(m.operations[1].rights==0&&m.operations[2].rights==3&&m.operations[3].rights==1);
 assert(!g.Commit());assert(g.ResetAfterGuestQuiescence());
 // Prepared-but-not-committed CPU access cancels rather than publishing a fake GPU result.
 ready(g,m);std::thread access([&]{assert(g.HandleCpuFault(A,true));});
 await(Phase::CancelRequested,g);assert(!g.Commit());
 assert(g.Materialize([]()noexcept{assert(false);return Gate::Publication{};}));access.join();
}
''')

    def test_failed_protection_and_delayed_fault_tombstone(self):
        self.execute(PREAMBLE + r'''
int main(){for(unsigned failed=1;failed<=2;++failed){Gate g;Model m;m.fail_at=failed;
 assert(g.Arm(range,views,4096,m.Backend())==Gate::ArmResult::Refused);
 assert(g.State()==Phase::Released&&m.count==failed+2);
 assert(g.HandleCpuFault(A,false)); // Delivery delayed until AFTER restore.
 assert(g.ResetAfterGuestQuiescence());}
 {Gate g;Model m;m.fail_at=2;m.fail_restore=true;
  assert(g.Arm(range,views,4096,m.Backend())==Gate::ArmResult::RestoreFailed);
  assert(g.State()==Phase::Failed&&!g.HandleCpuFault(A,false));assert(!g.CanonicalReleased());}
 Gate g;Model m;ready(g,m);assert(g.Commit());
 assert(g.Materialize([]()noexcept{return Gate::Publication{true,true};}));
 // Exact topology can be rearmed without replacing live signal metadata.
 ready(g,m);assert(g.CancelUnsubmitted());
 auto changed=range;changed.physical_owner++;
 auto inventory=views;for(auto&v:inventory)v.physical_owner++;
 auto calls=m.count;
 assert(g.Arm(changed,inventory,4096,m.Backend())==Gate::ArmResult::Refused&&m.count==calls);
 assert(g.HandleCpuFault(B,false));assert(!g.HandleCpuFault(B,true));
 assert(g.ResetAfterGuestQuiescence());
 assert(g.Arm(changed,inventory,4096,m.Backend())==Gate::ArmResult::Ready);
 assert(g.CancelUnsubmitted());
}
''')

    def test_transport_failure_does_not_claim_fault_or_expose_dirty_memory(self):
        self.execute(PREAMBLE + r'''
int main(){for(bool fail_notify:{false,true}){
 Gate g;Model m;auto backend=m.Backend();
 if(fail_notify)backend.notify=[](void*)noexcept{return false;};
 else backend.wait=[](void*,const std::atomic<Phase>*,Phase)noexcept{return false;};
 assert(g.Arm(range,views,4096,backend)==Gate::ArmResult::Ready);assert(g.Commit());
 assert(!g.HandleCpuFault(A,true));assert(g.State()==Phase::PublishRequested&&m.count==2);
 assert(g.Materialize([]()noexcept{return Gate::Publication{true,true};}));
 assert(m.count==4&&g.ResetAfterGuestQuiescence());
}}
''')

    def test_linux_mailbox_syscall_contract_and_signal_errno_preservation(self):
        mailbox = (ROOT/'src/executor/ps5_desktop/gen5_gpu_output_mailbox.h').read_text()
        implementation = support.block(mailbox, 'class Gen5GpuOutputMailbox') + ';'
        self.execute(PREAMBLE + r'''
#include <cerrno>
#include <climits>
#include <cstdarg>
constexpr int EFD_CLOEXEC=0x100,EFD_NONBLOCK=0x200;
constexpr int SYS_read=1,SYS_write=2,SYS_futex=3;
constexpr int FUTEX_WAIT_PRIVATE=4,FUTEX_WAKE_PRIVATE=5;
constexpr short POLLIN=1,POLLERR=8,POLLNVAL=32,POLLHUP=16;
struct pollfd{int fd;short events,revents;};
struct Reply{long value;int error;};
std::vector<Reply> replies;size_t cursor{};int opens{},closes{},last_op{},last_flags{};
std::atomic<Phase>* expected_word;uint32_t expected_phase;
int eventfd(unsigned init,int flags){assert(!init);last_flags=flags;++opens;return 7;}
int close(int fd){assert(fd==7);++closes;return 0;}
int poll(pollfd*p,size_t n,int timeout){assert(n==1&&timeout==-1&&p->fd==7);p->revents=POLLIN;return 1;}
long syscall(long number,...){va_list args;va_start(args,number);last_op=number;
 if(number==SYS_futex){auto*word=va_arg(args,std::atomic<Phase>*);int op=va_arg(args,int);
  assert(word==expected_word);
  if(op==FUTEX_WAIT_PRIVATE)assert(va_arg(args,uint32_t)==expected_phase);
  else {assert(op==FUTEX_WAKE_PRIVATE);assert(va_arg(args,int)==INT_MAX);}
 }else {assert(va_arg(args,int)==7);auto*data=va_arg(args,uint64_t*);assert(va_arg(args,size_t)==8);
  if(number==SYS_write)assert(*data==1);else {assert(number==SYS_read);*data=3;}}
 va_end(args);assert(cursor<replies.size());const auto reply=replies[cursor++];errno=reply.error;return reply.value;
}
using Gen5GpuOutputAuthority=Gate;
''' + implementation + r'''
int main(){Gen5GpuOutputMailbox box;Model model;assert(!box.Backend().wait);
 assert(!box.Open(&model,nullptr));assert(opens==0);
 assert(box.Open(&model,Model::Protect));assert(last_flags==(EFD_CLOEXEC|EFD_NONBLOCK));
 assert(!box.Open(&model,Model::Protect));auto backend=box.Backend();assert(backend.wait&&backend.notify);
 auto set=[](std::initializer_list<Reply> r){replies=r;cursor=0;errno=91;};
 set({{-1,EINTR},{8,0}});assert(backend.notify(backend.context)&&cursor==2&&errno==91);
 set({{-1,EAGAIN}});assert(box.NotifyCoordinator()&&errno==91);
 set({{-1,EBADF}});assert(!box.NotifyCoordinator()&&errno==91);
 set({{0,0}});assert(!box.NotifyCoordinator()&&errno==91);
 std::atomic<Phase> word{Phase::Publishing};expected_word=&word;expected_phase=(uint32_t)Phase::Publishing;
 for(int error:{0,EAGAIN,EINTR,EINVAL}){
  set({{error?-1:0,error}});assert(backend.wait(backend.context,&word,Phase::Publishing)==(error!=EINVAL));assert(errno==91);}
 set({{1,0}});backend.wake_waiters(backend.context,&word);assert(errno==91&&last_op==SYS_futex);
 set({{-1,EINTR},{8,0}});assert(box.WaitRequest());
 box.CloseAfterGuestQuiescence();assert(closes==1&&!box.Backend().notify&&!box.NotifyCoordinator());
 box.CloseAfterGuestQuiescence();assert(closes==1);
}
''')

    def test_protected_canonical_io_owns_mapping_and_checks_partial_error_transfers(self):
        header = (ROOT/'src/executor/ps5_desktop/gen5_protected_canonical_io.h').read_text()
        implementation = support.block(header, 'class Gen5ProtectedCanonicalIo') + ';'
        self.execute(PREAMBLE + r'''
#include <algorithm>
#include <memory>
#include <cstring>
#include <cerrno>
#include <climits>
namespace IoModel {
using Gen5GpuOutputAuthority=Gate;
using off_t=int64_t;
constexpr int O_RDWR=2,O_CLOEXEC=0x80000,PROT_READ=1,PROT_WRITE=2,PROT_NONE=0;
constexpr int MAP_PRIVATE=2,MAP_ANONYMOUS=32,_SC_PAGESIZE=30;
constexpr size_t SSIZE_MAX=INT64_MAX;
void*const MAP_FAILED=reinterpret_cast<void*>(~uintptr_t(0));
std::array<uint8_t,4096> private_page{};
unsigned opens{},closes{},transfers{},unmaps{},protects{};
int mode{};bool interrupt_once{};
int open(const char*path,int flags){assert(strcmp(path,"/proc/self/mem")==0&&flags==(O_RDWR|O_CLOEXEC));++opens;return 9;}
int close(int fd){assert(fd==9);++closes;return 0;}
long sysconf(int name){assert(name==_SC_PAGESIZE);return 4096;}
void*mmap(void*,size_t n,int p,int flags,int fd,off_t offset){
 assert(n==4096&&p==3&&flags==(MAP_PRIVATE|MAP_ANONYMOUS)&&fd==-1&&offset==0);return private_page.data();}
int mprotect(void*p,size_t n,int){assert(p==private_page.data()&&n==4096);++protects;return 0;}
int munmap(void*p,size_t n){assert(p==private_page.data()&&n==4096);++unmaps;return 0;}
int64_t transfer(int fd,void*p,size_t n,off_t at,bool write){assert(fd==9);++transfers;
 if(interrupt_once){interrupt_once=false;errno=EINTR;return -1;}
 if(mode==1)return 0;if(mode==2){errno=EFAULT;return -1;}if(mode==3)return int64_t(n)+1;
 if(mode==4)n=std::min<size_t>(n,3);
 if(write)memcpy(reinterpret_cast<void*>(at),p,n);else memcpy(p,reinterpret_cast<void*>(at),n);
 return n;
}
int64_t pread(int f,void*p,size_t n,off_t a){return transfer(f,p,n,a,false);}
int64_t pwrite(int f,const void*p,size_t n,off_t a){return transfer(f,const_cast<void*>(p),n,a,true);}
''' + implementation + r'''
}
int main(){using namespace IoModel;
 auto access=Gen5ProtectedCanonicalIo::OpenForCurrentProcess();assert(access&&opens==1&&protects==2&&unmaps==1);
 std::array<uint8_t,32> canonical{},copy{};for(unsigned i=0;i<32;++i)canonical[i]=(uint8_t)i;
 bool destroyed=false;
 auto pin=std::shared_ptr<const void>(canonical.data(),[&](auto*){destroyed=true;});
 Gate::Range r{(uint64_t)canonical.data(),32,0,123};
 auto receipt=Gen5ProtectedCanonicalIo::AdmitPrivate(access,r,pin);assert(receipt);
 assert(!Gen5ProtectedCanonicalIo::AdmitPrivate(access,r,{}));
 assert(!Gen5ProtectedCanonicalIo::AdmitPrivate(access,{UINT64_MAX,32,0,123},pin));
 pin.reset();access.reset();assert(!destroyed&&closes==0);
 auto before=transfers;assert(!receipt->Read({copy.data(),31})&&transfers==before);
 mode=4;interrupt_once=true;assert(receipt->Read(copy)&&copy==canonical);
 copy.fill(73);assert(receipt->Write(copy)&&copy==canonical);
 for(mode=1;mode<=3;++mode){assert(!receipt->Read(copy));assert(!receipt->Write(copy));}
 receipt.reset();assert(destroyed&&closes==1);
 // Missing kernel capability: probe touches only its private scratch, closes
 // the descriptor and refuses access without an invented supported route.
 mode=2;assert(!Gen5ProtectedCanonicalIo::OpenForCurrentProcess());assert(closes==2&&unmaps==2);
}
''')

    def test_real_host_faults_on_shared_alias_see_published_bytes_before_retry(self):
        self.execute(PREAMBLE + r'''
#ifdef _WIN32
#define NOMINMAX
#include <windows.h>
Gate* active;
LONG CALLBACK Handler(EXCEPTION_POINTERS* e){
 if(e->ExceptionRecord->ExceptionCode==EXCEPTION_ACCESS_VIOLATION&&
    e->ExceptionRecord->ExceptionInformation[0]<=1&&active->HandleCpuFault(
     e->ExceptionRecord->ExceptionInformation[1],e->ExceptionRecord->ExceptionInformation[0]==1))
  return EXCEPTION_CONTINUE_EXECUTION;
 return EXCEPTION_CONTINUE_SEARCH;
}
bool ProtectReal(void*,uint64_t a,size_t n,uint32_t p)noexcept{DWORD old;
 return VirtualProtect(reinterpret_cast<void*>(a),n,!p?PAGE_NOACCESS:(p&2)?PAGE_READWRITE:PAGE_READONLY,&old)!=0;}
int main(){HANDLE file=CreateFileMappingW(INVALID_HANDLE_VALUE,nullptr,PAGE_READWRITE,0,65536,nullptr);assert(file);
 auto*a=(uint8_t*)MapViewOfFile(file,FILE_MAP_ALL_ACCESS,0,0,65536);
 auto*b=(uint8_t*)MapViewOfFile(file,FILE_MAP_ALL_ACCESS,0,0,65536);
 // Private coordinator mapping, NEVER exposed to a guest or HLE pointer.
 auto*canonical=(uint8_t*)MapViewOfFile(file,FILE_MAP_ALL_ACCESS,0,0,65536);assert(a&&b&&canonical);
 Gate g;active=&g;Model m;auto backend=m.Backend();backend.protect=ProtectReal;
 std::array<Gate::View,2> inventory{{{(uint64_t)a,65536,0,19,3,false},{(uint64_t)b,65536,0,19,3,false}}};
 Gate::Range output{(uint64_t)a,4096,0,19};
 auto handler=AddVectoredExceptionHandler(1,Handler);assert(handler);
 for(bool write:{false,true}){
  canonical[83]=1;assert(g.Arm(output,inventory,4096,backend)==Gate::ArmResult::Ready);assert(g.Commit());
  std::atomic<bool> done{};uint8_t observed{};
  std::thread cpu([&]{volatile uint8_t*memory=b;
   if(write)memory[83]=77;else observed=memory[83];done=true;});
  await(Phase::PublishRequested,g);assert(!done);
  assert(g.Materialize([&]()noexcept{assert(!done);canonical[83]=42;return Gate::Publication{true,true};}));
  cpu.join();assert(done);assert(write?canonical[83]==77:observed==42);
 }
 assert(g.ResetAfterGuestQuiescence());RemoveVectoredExceptionHandler(handler);
 UnmapViewOfFile(a);UnmapViewOfFile(b);UnmapViewOfFile(canonical);CloseHandle(file);
}
#else
int main(){Gate g;Model m;ready(g,m);assert(g.CancelUnsubmitted());}
#endif
''')

    def test_actual_materializer_requires_retirement_and_preserves_full_canonical_padding(self):
        header = (ROOT/'src/executor/ps5_desktop/gen5_gpu_output_publication.h').as_posix()
        self.execute(PREAMBLE + '\n#include "' + header + '"\n' + r'''
#include <algorithm>
using Lsx4::Ps5Desktop::Gen5CanonicalImageUpdate;
using Lsx4::Ps5Desktop::Gen5GpuOutputPublication;
int main(){for(unsigned failure=0;failure<4;++failure){
 auto plan=Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,17*16*4});assert(plan);
 auto publication=Gen5GpuOutputPublication::Create(plan);assert(publication&&publication->OwnedBytes()>4096);
 std::array<uint8_t,4096> canonical;canonical.fill(0xa7);
 std::array<uint8_t,17*16*4> gpu;
 for(unsigned i=0;i<gpu.size();++i)gpu[i]=(uint8_t)(i*17);
 std::array<uint8_t,17*16*4> readback{};
 Gate g;Model m;const Gate::Range r{A,4096,0,71};
 assert(g.Arm(r,views,4096,m.Backend())==Gate::ArmResult::Ready);assert(g.Commit());
 std::atomic<bool> returned{};bool handled{};
 std::thread cpu([&]{handled=g.HandleCpuFault(B+7,false);returned=true;});
 await(Phase::PublishRequested,g);unsigned downloads{},reads{},writes{};
 const bool done=publication->Materialize(g,readback,
  [&](auto destination)noexcept{++downloads;assert(!returned&&g.State()==Phase::Publishing);
   if(failure==1)return false;std::copy(gpu.begin(),gpu.end(),destination.begin());return true;},
  [&](auto scratch)noexcept{++reads;assert(downloads==1&&!returned);
   if(failure==2)return false;std::copy(canonical.begin(),canonical.end(),scratch.begin());return true;},
  [&](auto scratch)noexcept{++writes;assert(reads==1&&!returned);
   if(failure==3){canonical[0]=scratch[0];return false;}
   std::copy(scratch.begin(),scratch.end(),canonical.begin());return true;});
 cpu.join();assert(returned&&done==(failure==0)&&handled==(failure==0));
 assert(downloads==1&&reads==(failure==1?0:1)&&writes==(failure==1||failure==2?0:1));
 if(failure){assert(g.State()==Phase::Failed&&m.count==2);}
 else {assert(g.State()==Phase::Released&&m.count==4);
  for(unsigned y=0;y<16;++y)for(unsigned x=0;x<256;++x)
   assert(canonical[y*256+x]==(x<68?gpu[y*68+x]:0xa7));}
}
 // Malformed mapping/shape does not start GPU work or touch canonical memory.
 Gate g;Model m;ready(g,m);assert(g.Commit());
 auto p=Gen5GpuOutputPublication::Create(Gen5CanonicalImageUpdate::Create({0,17,16,4,4096,1088}));
 std::array<uint8_t,1088> data;
 auto never=[](auto)noexcept{assert(false);return false;};
 assert(!p->Materialize(g,data,never,never,never));assert(g.State()==Phase::GpuOwned&&m.count==2);
 assert(g.Materialize([]()noexcept{return Gate::Publication{true,true};}));
}
''')


if __name__ == '__main__':
    unittest.main()
