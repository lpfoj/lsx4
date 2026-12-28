"""Execute the runtime's point handoff and callback against real bounded owners."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as extract
from tests import test_ps5_submission_retirement_execution as retirement

ROOT = Path(__file__).resolve().parents[1]


class AsyncSuspendPoint(unittest.TestCase):
    execute = retirement.SubmissionRetirement.execute

    def fixture(self):
        source = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        cpp = retirement.SubmissionRetirement().queue_fixture() + r'''
#include <mutex>
#include <string>
using Ps5SubmissionRetirement=Gen5SubmissionRetirement;
using Ps5SubmissionWorker=Gen5CommandWorker<Ps5SubmissionRetirement,
 16,16*sizeof(Ps5SubmissionRetirement)>;
Ps5SubmissionWorker g_gen5_submission_worker;
std::atomic<bool>g_gen5_submission_worker_active{};
std::atomic<uint64_t>g_gen5_submission_accepted{},g_gen5_submission_completed{};
std::atomic<unsigned>resets{},fallbacks{},failures{};
struct {std::mutex mutex;bool initialized=true;std::atomic<bool>shutdown_requested{};
 struct {void SuspendGraphics(){++resets;}}agc_native_queues;}g_runtime;
std::mutex g_agc_submit_mutex;
struct Ps5ExecutionLease {void EnterLocked(){}};
void ClearRuntimePauseForShutdown(){}
void SetRuntimeStatus(const char*){++failures;}
void PostGraphicsSubmissionComplete(){++events;}
int pthread_self(){return 1;}int pthread_setname_np(int,const char*){return 0;}
constexpr int ANDROID_LOG_INFO=1,ANDROID_LOG_ERROR=2;
template<class...T>void __android_log_print(T...){}
template<class...T>void __android_log_write(T...){}
struct GpuGuestMemoryContext {static bool Read(){return true;}static bool Write(){return true;}};
std::shared_ptr<Gen5QueuedProducer>captured_owner;
Gen5SubmissionCapture capture=Gen5SubmissionCapture::Captured;
bool fallback_ok=true;
namespace Lsx4::Ps5Desktop {
Gen5SubmissionCapture CaptureVulkanGen5SubmissionRetirement(bool(*)(),bool(*)(),void*context,
 Gen5SubmissionRetirement&job){assert(context);
 if(capture==Gen5SubmissionCapture::Captured&&captured_owner)assert(job.Add(captured_owner));
 return capture;}}
bool CompleteGen5SuspendPoint(){++fallbacks;return fallback_ok;}
'''
        for name in ('bool DrainGen5SubmissionCompletions()',
                     'bool ExecuteGen5SubmissionCompletion(',
                     'bool QueueGen5SubmissionCompletion(',
                     'void ResetGen5SuspendGraphics()',
                     'bool ExecuteGen5SuspendPoint('):
            cpp += extract.block(source, name) + '\n'
        return cpp

    def test_point_returns_before_gpu_next_commands_run_and_no_graphics_event_is_faked(self):
        self.execute(self.fixture() + r'''
struct Command {bool point{};Gen5SuspendPoint::Owner owner;};
std::atomic<unsigned>next_command{};
bool command(void*,Command&job){
 if(!job.point){++next_command;return true;}
 const bool ok=ExecuteGen5SuspendPoint(job.owner);job.owner.Finish(ok);return ok;}
int main(){
 auto native=std::make_shared<Waiter>();captured_owner=make(native);
 Gen5SuspendPoint gate;Command point;point.point=true;
 assert(gate.Acquire(point.owner));
 Gen5CommandWorker<Command>commands;assert(commands.Start(command,nullptr));
 using Admission=decltype(commands)::Admission;
 assert(commands.Submit(std::move(point),sizeof(Command))==Admission::Accepted);
 until([&]{return native->entered.load();});
 Command following;assert(commands.Submit(std::move(following),sizeof(Command))==Admission::Accepted);
 until([&]{return next_command.load()==1;});
 assert(commands.Drain()&&resets==1&&!fallbacks&&!events);
 std::atomic<bool>entered{},next_done{};
 std::thread next([&]{Gen5SuspendPoint::Owner owner;entered=true;
  assert(gate.Acquire(owner));next_done=true;owner.Finish(true);});
 until([&]{return entered.load();});assert(!next_done&&!events);
 native->ready=true;next.join();assert(DrainGen5SubmissionCompletions());
 assert(next_done&&native->waits==1&&events==0&&g_gen5_submission_completed==1);
 commands.Stop();g_gen5_submission_worker.Stop();
}
''')

    def test_failed_gpu_point_wakes_with_failure_and_never_posts_graphics_event(self):
        self.execute(self.fixture() + r'''
int main(){
 auto native=std::make_shared<Waiter>();native->fail=true;captured_owner=make(native);
 Gen5SuspendPoint gate;Gen5SuspendPoint::Owner point;assert(gate.Acquire(point));
 assert(ExecuteGen5SuspendPoint(point)&&!point);
 until([&]{return native->entered.load();});
 std::thread next([&]{Gen5SuspendPoint::Owner owner;assert(!gate.Acquire(owner));});
 native->ready=true;next.join();assert(!DrainGen5SubmissionCompletions());
 assert(events==0&&failures==1&&g_runtime.shutdown_requested);
 g_gen5_submission_worker.Stop();
}
''')

    def test_queue_refusal_still_waits_real_gpu_before_releasing_gate(self):
        self.execute(self.fixture() + r'''
int main(){
 g_gen5_submission_worker.Stop();
 auto native=std::make_shared<Waiter>();captured_owner=make(native);
 Gen5SuspendPoint gate;Gen5SuspendPoint::Owner point;assert(gate.Acquire(point));
 std::atomic<bool>returned{};
 std::thread command([&]{assert(ExecuteGen5SuspendPoint(point));returned=true;});
 until([&]{return native->entered.load();});assert(!returned&&!events);
 native->ready=true;command.join();assert(returned&&!point&&native->waits==1);
 Gen5SuspendPoint::Owner next;assert(gate.Acquire(next));next.Finish(true);
 assert(resets==1&&fallbacks==0&&events==0);
}
''')

    def test_capture_refusal_and_failure_keep_original_synchronous_boundary(self):
        self.execute(self.fixture() + r'''
int main(){
 Gen5SuspendPoint gate;Gen5SuspendPoint::Owner point;assert(gate.Acquire(point));
 capture=Gen5SubmissionCapture::Refused;
 assert(ExecuteGen5SuspendPoint(point)&&point&&resets==1&&fallbacks==1);
 point.Finish(true);assert(gate.Acquire(point));
 fallback_ok=false;assert(!ExecuteGen5SuspendPoint(point)&&resets==1&&fallbacks==2);
 point.Finish(false);gate.ResetSession();assert(gate.Acquire(point));
 capture=Gen5SubmissionCapture::Failed;
 assert(!ExecuteGen5SuspendPoint(point)&&point&&resets==1&&fallbacks==2);
 point.Finish(false);assert(events==0);
}
''')

    def test_ordinary_completion_still_posts_only_after_retirement(self):
        self.execute(self.fixture() + r'''
int main(){
 auto native=std::make_shared<Waiter>();auto owner=make(native);
 Gen5SubmissionRetirement job;assert(job.Add(owner));
 assert(QueueGen5SubmissionCompletion(job));
 until([&]{return native->entered.load();});assert(!events);
 native->ready=true;assert(DrainGen5SubmissionCompletions());
 assert(events==1&&resets==0);g_gen5_submission_worker.Stop();
}
''')

    def test_cancelled_callback_owner_cannot_report_success_in_new_session(self):
        self.execute(self.fixture() + r'''
int main(){
 auto native=std::make_shared<Waiter>();captured_owner=make(native);
 Gen5SuspendPoint gate;Gen5SuspendPoint::Owner point;assert(gate.Acquire(point));
 assert(ExecuteGen5SuspendPoint(point));until([&]{return native->entered.load();});
 g_runtime.initialized=false;native->ready=true;assert(DrainGen5SubmissionCompletions());
 Gen5SuspendPoint::Owner next;assert(!gate.Acquire(next)&&events==0);
 g_gen5_submission_worker.Stop();assert(g_gen5_submission_worker.ResetSession());
 gate.ResetSession();assert(gate.Acquire(next));next.Finish(true);
}
''')


class PassiveAsyncSuspendPoint(AsyncSuspendPoint):
    """Compile the actual runtime completion body with the new selector ON."""
    def fixture(self):
        cpp=super().fixture()
        cpp=cpp.replace('int pthread_self(){return 1;}int pthread_setname_np(int,const char*){return 0;}',
            'std::atomic<bool> completion_entered{};int pthread_self(){return 1;}'
            'int pthread_setname_np(int,const char*){completion_entered=true;return 0;}')
        return ('#define LSX4_PS5_PASSIVE_COMPLETION_RETIREMENT 1\n'
            'bool Ps5AsyncSubmissionCompletionSelected(){return true;}\n'+cpp)

    def test_actual_runtime_worker_keeps_scheduled_producer_pending_without_forcing_submission(self):
        self.execute(self.fixture()+r'''
struct Pending:Waiter{std::atomic<unsigned>forced{};
 void RequestSubmission()noexcept override{++forced;}};
int main(){auto native=std::make_shared<Pending>();auto prepared=Gen5QueuedProducer::Prepare(native);
 auto owner=prepared.Producer();assert(prepared.MarkScheduled(7));
 Ps5SubmissionRetirement job;assert(job.Add(owner)&&QueueGen5SubmissionCompletion(job));
 until([&]{return completion_entered.load();});std::this_thread::sleep_for(std::chrono::milliseconds(20));
 assert(!native->forced&&!native->entered&&!events&&!g_gen5_submission_completed);
 assert(owner->CurrentStatus()==Gen5QueuedProducer::Status::Scheduled&&!owner->CanReleaseResources());
 prepared.Accept();until([&]{return native->entered.load();});assert(!events&&!owner->CanReleaseResources());
 native->ready=true;assert(DrainGen5SubmissionCompletions());
 assert(events==1&&g_gen5_submission_completed==1&&native->waits==1&&!native->forced);
 g_gen5_submission_worker.Stop();
}
''')


if __name__ == '__main__':
    unittest.main()
