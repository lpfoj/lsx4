"""Actual legacy and EOP event publishers with native-fence ownership."""
from pathlib import Path
import unittest
from tests import test_ps5_native_submission_batch_execution as native
from tests import test_exact_snapshot_retry_execution as extract

ROOT=Path(__file__).resolve().parents[1]


class ExplicitPacketInterrupts(unittest.TestCase):
    def execute(self,body):native.NativeSubmissionBatch.execute(self,body,'')

    def fixture(self,enabled=True):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        cpp=native.PREAMBLE+r'''
#include "gen5_submission_retirement.h"
#include <cstring>
#include <deque>
#include <unordered_map>
bool selected=true;bool Ps5AsyncSubmissionCompletionSelected(){return selected;}
std::atomic<uint64_t>g_dcb_completion_events{};
constexpr int ANDROID_LOG_INFO=1;
template<class...T>void __android_log_print(T...){}
struct Registration {uint64_t event_queue;int id;uint64_t user_data;};
std::vector<Registration>g_graphics_eq_events{{2,0,17},{3,0,29}};
using Event=std::array<uint8_t,0x20>;
struct {std::mutex mutex;std::unordered_map<uint64_t,std::deque<Event>>guest_event_queues{{2,{}},{3,{}}};
 struct {unsigned notifications{};void notify_all(){++notifications;}}guest_event_queue_condition;
}g_runtime;
uint64_t context(const Event&e){uint64_t value{};std::memcpy(&value,e.data()+0x10,8);return value;}
'''
        cpp+=extract.block(source,'void PostGraphicsEqEvents(')
        cpp+=extract.block(source,'void PostGraphicsSubmissionComplete() {')
        return '#define __ANDROID__ 1\n'+('#define LSX4_PS5_EXPLICIT_PACKET_INTERRUPTS_ONLY 1\n' if enabled else '')+cpp

    def test_selected_dcb_decode_does_not_enqueue_or_wake_but_real_context_zero_is_retained(self):
        self.execute(self.fixture()+r'''
int main(){for(unsigned i=0;i<32;++i)PostGraphicsSubmissionComplete();
 assert(!g_dcb_completion_events&&!g_runtime.guest_event_queue_condition.notifications);
 assert(g_runtime.guest_event_queues.at(2).empty()&&g_runtime.guest_event_queues.at(3).empty());
 const std::array<uint32_t,3>contexts{0,42,0};PostGraphicsEqEvents(contexts);
 for(auto queue:{2,3}){const auto&events=g_runtime.guest_event_queues.at(queue);
  assert(events.size()==3&&context(events[0])==0&&context(events[1])==42&&context(events[2])==0);}
 assert(g_runtime.guest_event_queue_condition.notifications==1);}
''')

    def test_unselected_title_retains_original_dcb_events_and_notification_count(self):
        self.execute(self.fixture()+r'''
int main(){selected=false;PostGraphicsSubmissionComplete();
 assert(g_dcb_completion_events==2&&g_runtime.guest_event_queue_condition.notifications==1);
 for(auto queue:{2,3}){const auto&events=g_runtime.guest_event_queues.at(queue);
 assert(events.size()==1&&context(events.front())==0);}}
''')

    def test_build_flag_off_retains_original_even_when_a_private_marker_would_select(self):
        self.execute(self.fixture(False)+r'''
int main(){PostGraphicsSubmissionComplete();assert(g_dcb_completion_events==2);
 assert(g_runtime.guest_event_queues.at(2).size()==1&&g_runtime.guest_event_queue_condition.notifications==1);}
''')

    def test_real_packet_contexts_remain_blocked_until_the_actual_native_gpu_fence(self):
        self.execute(self.fixture()+r'''
int main(){auto s=std::make_shared<State>();s->complete=false;std::mutex mutex;
 Queue queue(std::chrono::milliseconds(1000));auto a=prepare(s,mutex);
 const std::array commands{handle<VkCommandBuffer>(11)};auto producer=a.resolution.Producer();
 assert(queue.Enqueue(a.native,a.resolution,commands));
 Gen5SubmissionRetirement owner;assert(owner.Add(producer));
 std::thread callback([&]{assert(owner.AwaitRetirement());
  const std::array<uint32_t,2>contexts{0,71};PostGraphicsEqEvents(contexts);PostGraphicsSubmissionComplete();});
 auto end=std::chrono::steady_clock::now()+std::chrono::seconds(5);
 while(!s->entered){assert(std::chrono::steady_clock::now()<end);std::this_thread::yield();}
 assert(g_runtime.guest_event_queues.at(2).empty()&&!g_dcb_completion_events);
 s->complete=true;callback.join();
 const auto&events=g_runtime.guest_event_queues.at(2);
 assert(events.size()==2&&context(events[0])==0&&context(events[1])==71);
 assert(!g_dcb_completion_events&&s->waits==1&&producer->CanReleaseResources());queue.Close();}
''')
