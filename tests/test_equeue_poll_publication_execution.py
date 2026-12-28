"""Execute kernel queue bodies with a deterministic publication during poll/clear.

The sole injected hook is after copying an event to the result. It schedules a
concurrent real TriggerEvent call before the poll clears the consumed event.
The old unlocked path loses that publication; a serialized poll preserves it.
"""
import os,subprocess,tempfile,unittest
from pathlib import Path
from tests.test_pthread_cond_deadline_execution import compiler_command
ROOT=Path(__file__).resolve().parents[1]
SOURCE=Path(os.environ.get('LSX4_EQUEUE_SOURCE',ROOT/'funnel-arm/src/core/libraries/kernel/equeue.cpp'))
def extract(text,signature):
 a=text.index(signature);p=text.index('{',a);q=p+1;depth=1
 while depth:depth+=(text[q]=='{')-(text[q]=='}');q+=1
 return text[a:q]
PRE=r'''
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <functional>
#include <future>
#include <iostream>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>
#include <vector>
using u64=std::uint64_t;using s16=std::int16_t;using OrbisKernelUseconds=std::uint32_t;
namespace Common{enum class CpuTuningEvent{WaitParks};void NoteCpuTuningEvent(CpuTuningEvent){}}
struct ProbeMutex {
 std::mutex inner;std::function<void()> before_lock;
 static thread_local ProbeMutex* held;
 void lock(){if(before_lock)before_lock();inner.lock();held=this;}
 void unlock(){held=nullptr;inner.unlock();}
};
thread_local ProbeMutex* ProbeMutex::held=nullptr;
struct OrbisKernelEvent {
 enum Filter:s16{None=0,User=-11,VideoOut=-13,GraphicsCore=-14,Timer=-7,HrTimer=-15};
 enum Flags:unsigned{Clear=0x20,OneShot=0x10};
 u64 ident=0;Filter filter=GraphicsCore;unsigned flags=Clear;unsigned fflags=0;u64 data=0;void*udata=nullptr;
};
struct EqueueEvent {
 OrbisKernelEvent event;bool is_triggered=false;
 void Clear(){is_triggered=false;event.fflags=0;event.data=0;}
 void Trigger(void*data){is_triggered=true;event.data=reinterpret_cast<uintptr_t>(data);}
 void TriggerUser(void*data){is_triggered=true;event.udata=data;}
 void TriggerTimer(){is_triggered=true;++event.data;}
 void TriggerDisplay(void*){throw std::runtime_error("display not part of this fixture");}
 bool IsTriggered()const{return is_triggered;}
};
std::function<void()> after_copy;
struct EqueueInternal {
 ProbeMutex m_mutex;std::condition_variable_any m_cond;std::vector<EqueueEvent>m_events;
 bool HasSmallTimer(){return false;}
 int WaitForSmallTimer(OrbisKernelEvent*,int,unsigned){throw std::runtime_error("timer not expected");}
 int WaitForEvents(OrbisKernelEvent*,int,const OrbisKernelUseconds*);
 bool TriggerEvent(u64,s16,void*);
 int GetTriggeredEvents(OrbisKernelEvent*,int);
};
static void require(bool ok,const char*why){if(!ok)throw std::runtime_error(why);}
'''
MAIN=r'''
int main(){try{
 OrbisKernelUseconds poll=0;OrbisKernelEvent result[3];
 {
  EqueueInternal q;q.m_events.emplace_back();q.m_events[0].event.ident=64;
  require(q.TriggerEvent(64,-14,reinterpret_cast<void*>(1)),"initial event");
  std::promise<void>start,attempt,finished;
  auto start_f=start.get_future();auto attempt_f=attempt.get_future();auto finished_f=finished.get_future();
  std::atomic<bool>producer=false;
  q.m_mutex.before_lock=[&]{if(producer.load())attempt.set_value();};
  std::thread t([&]{start_f.wait();producer=true;
   q.TriggerEvent(64,-14,reinterpret_cast<void*>(2));producer=false;finished.set_value();});
  after_copy=[&]{bool locked=ProbeMutex::held==&q.m_mutex;start.set_value();
   if(locked)attempt_f.wait();else finished_f.wait();};
  auto first=q.WaitForEvents(result,1,&poll);after_copy={};t.join();q.m_mutex.before_lock={};
  require(first==1&&result[0].data==1,"poll returns its original event");
  auto second=q.WaitForEvents(result,1,&poll);
  require(second==1&&result[0].data==2,"publication during poll/clear was lost");
  require(q.WaitForEvents(result,1,&poll)==0,"CLEAR consumes exactly once");
  std::cout<<"PASS concurrent IRQ publication survives poll/clear\n";
 }
 {
  EqueueInternal q;
  for(int i=0;i<3;i++){q.m_events.emplace_back();q.m_events.back().event.ident=64+i;}
  q.m_events[1].event.flags=OrbisKernelEvent::OneShot;
  require(!q.TriggerEvent(99,-14,nullptr),"unknown identifier must not trigger");
  require(!q.TriggerEvent(64,-11,nullptr),"wrong filter must not trigger");
  for(int i=0;i<3;i++)require(q.TriggerEvent(64+i,-14,reinterpret_cast<void*>(10+i)),"trigger fixture");
  require(q.WaitForEvents(result,1,&poll)==1&&result[0].ident==64,"result limit");
  require(q.WaitForEvents(result,3,&poll)==2&&result[0].ident==65&&result[1].ident==66,"remaining events");
  require(q.m_events.size()==2&&q.WaitForEvents(result,3,&poll)==0,"oneshot deletion and clear");
  std::cout<<"PASS result limit, distinct identifiers/filters, clear, oneshot\n";
 }
 {
  EqueueInternal q;q.m_events.emplace_back();q.m_events[0].event.ident=64;
  std::promise<void>unlocked;auto unlocked_f=unlocked.get_future();
  std::atomic<bool>first=true;
  // A real condition-variable wait releases m_mutex before the producer enters.
  std::thread producer([&]{q.TriggerEvent(64,-14,reinterpret_cast<void*>(9));});
  require(q.WaitForEvents(result,1,nullptr)==1&&result[0].data==9,"blocking wait observes publication");producer.join();
  OrbisKernelUseconds timeout=1;
  require(q.WaitForEvents(result,1,&timeout)==0,"finite empty wait times out");
  std::cout<<"PASS blocking/timed paths retain semantics\n";
 }
 return 0;
}catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 23;}}
'''
class EqueuePollPublicationExecution(unittest.TestCase):
 def test_publication_survives_poll_clear(self):
  text=SOURCE.read_text()
  bodies=[extract(text,s)for s in ['int EqueueInternal::WaitForEvents(', 'bool EqueueInternal::TriggerEvent(', 'int EqueueInternal::GetTriggeredEvents(']]
  self.assertEqual(bodies[2].count('ev[count++] = it->event;'),1)
  bodies[2]=bodies[2].replace('ev[count++] = it->event;', 'ev[count++] = it->event; if(after_copy)after_copy();')
  cc,env,msvc=compiler_command()
  with tempfile.TemporaryDirectory(prefix='equeue-poll-')as tmp:
   d=Path(tmp);src=d/'test.cpp';exe=d/('test.exe'if os.name=='nt'else'test')
   src.write_text(PRE+'\n'.join(bodies)+MAIN)
   args=cc+[str(src),'/Fe:'+str(exe)]if msvc else cc+[str(src),'-pthread','-o',str(exe)]
   r=subprocess.run(args,cwd=d,env=env,capture_output=True,text=True,timeout=120)
   self.assertEqual(r.returncode,0,r.stdout+r.stderr)
   r=subprocess.run([str(exe)],cwd=d,capture_output=True,text=True,timeout=20)
   self.assertEqual(r.returncode,0,r.stdout+r.stderr)
   self.assertIn('PASS concurrent IRQ',r.stdout)
if __name__=='__main__':unittest.main()
