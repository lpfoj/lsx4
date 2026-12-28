"""Execute PS5 previous-point admission and the real Vulkan boundary body."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]


class SuspendPoint(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_actual_runtime_waits_submission_callbacks_before_gpu_boundary(self):
        source = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        body = support.block(source, 'bool CompleteGen5SuspendPoint()')
        self.execute(r'''
#include <cassert>
#include <vector>
std::vector<int>order;bool submission_ok=true,gpu_ok=true;
class GpuGuestMemoryContext {public:
 GpuGuestMemoryContext(){order.push_back(1);}
 ~GpuGuestMemoryContext(){order.push_back(4);}
 static bool Read(){return true;}static bool Write(){return true;}};
bool DrainGen5SubmissionCompletions(){order.push_back(2);return submission_ok;}
namespace Lsx4::Ps5Desktop {
bool CompleteVulkanGen5SuspendPoint(bool(*r)(),bool(*w)(),void*ctx){
 assert(r==&GpuGuestMemoryContext::Read&&w==&GpuGuestMemoryContext::Write&&ctx);
 order.push_back(3);return gpu_ok;}}
''' + body + r'''
int main(){
 assert(CompleteGen5SuspendPoint()&&(order==std::vector<int>{1,2,3,4}));
 order.clear();submission_ok=false;
 assert(!CompleteGen5SuspendPoint()&&(order==std::vector<int>{1,2,4}));
 order.clear();submission_ok=true;gpu_ok=false;
 assert(!CompleteGen5SuspendPoint()&&(order==std::vector<int>{1,2,3,4}));
}
''')

    def test_move_cancellation_failure_shutdown_and_new_session(self):
        include = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "' + (
            ROOT/'src/executor/ps5_desktop/gen5_command_job.h').as_posix() + '"\n'
        self.execute(include+r'''
#include <atomic>
#include <cassert>
#include <thread>
#include <type_traits>
using namespace Lsx4::Ps5Desktop;
static_assert(std::is_nothrow_move_constructible_v<Gen5CommandJob>);
static_assert(std::is_nothrow_move_assignable_v<Gen5CommandJob>);
static_assert(!std::is_copy_constructible_v<Gen5CommandJob>);
int main(){
 Gen5SuspendPoint point;Gen5CommandJob first;
 assert(point.Acquire(first.suspend_point));
 assert(!point.Acquire(first.suspend_point));
 Gen5CommandJob owned=std::move(first);assert(!first.suspend_point&&owned.suspend_point);
 std::atomic<bool>entered{},done{};
 std::thread next([&]{entered=true;Gen5SuspendPoint::Owner receipt;
  assert(point.Acquire(receipt));done=true;receipt.Finish(false);});
 while(!entered)std::this_thread::yield();assert(!done);
 owned.suspend_point.Finish(true);next.join();
 Gen5SuspendPoint::Owner refused;assert(!point.Acquire(refused));
 point.ResetSession();assert(point.Acquire(refused));
 std::thread cancelled([&]{Gen5SuspendPoint::Owner r;assert(!point.Acquire(r));});
 // Moving over the last owner cancels even while the gate retains its receipt.
 refused=Gen5SuspendPoint::Owner{};cancelled.join();
 assert(!point.Acquire(refused));
 point.ResetSession();assert(point.Acquire(refused));
 std::thread stopped([&]{Gen5SuspendPoint::Owner r;assert(!point.Acquire(r));});
 point.Stop();stopped.join();refused.Finish(true);
 assert(!point.Acquire(refused));point.ResetSession();assert(point.Acquire(refused));
 refused.Finish(true);assert(point.Acquire(refused));refused.Finish(true);
}
''')

    def test_actual_gpu_point_publishes_pending_and_retires_even_empty_colors(self):
        source = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        body = support.block(source, 'bool CompleteVulkanGen5SuspendPoint(')
        self.execute(r'''
#include <cassert>
#include <mutex>
#include <vector>
using VulkanGen5ReadBytes=void*;using VulkanGen5WriteBytes=void*;
enum class Gen5DeferOutputResult {Fallback,Protected,Fatal};
constexpr int VK_SUCCESS=0;
struct {bool active{};unsigned publish_failures{};}g_pending_colors;
struct Presenter {bool permanently_failed{};int device=1;std::vector<int>deferred_draws;
 struct {bool accepted{};bool AcceptedPrefix(){return accepted;}}early_draw_submission;
 unsigned queued_draw_count{};}g_presenter;
std::mutex g_mutex;unsigned drains{},queues{},releases{};
bool drain_failure{},release_failure{},publication_failure{};
Gen5DeferOutputResult route=Gen5DeferOutputResult::Protected;
Gen5DeferOutputResult TryQueueGen5PendingOutputs(Presenter&,void*,void*,void*,bool a,bool b){
 assert(!a&&b);++queues;return route;}
void ReleaseGen5PendingColorsLocked(Presenter&p,void*,void*,void*){
 ++releases;g_pending_colors.active=false;if(release_failure)p.permanently_failed=true;
 if(publication_failure)++g_pending_colors.publish_failures;}
int DrainGen5DeferredDraws(Presenter&){++drains;return drain_failure?-1:0;}
''' + body + r'''
void reset(){g_presenter=Presenter{};g_pending_colors.active=false;
 drains=queues=releases=0;drain_failure=release_failure=publication_failure=false;}
int main(){
 reset();g_presenter.queued_draw_count=3;
 assert(CompleteVulkanGen5SuspendPoint(nullptr,nullptr,nullptr)&&drains==1&&queues==0);
 reset();g_pending_colors.active=true;
 assert(CompleteVulkanGen5SuspendPoint(nullptr,nullptr,nullptr)&&drains==1&&queues==1&&!releases);
 reset();g_pending_colors.active=true;route=Gen5DeferOutputResult::Fallback;
 assert(CompleteVulkanGen5SuspendPoint(nullptr,nullptr,nullptr)&&releases==1&&drains==1);
 reset();g_pending_colors.active=true;route=Gen5DeferOutputResult::Fatal;
 assert(!CompleteVulkanGen5SuspendPoint(nullptr,nullptr,nullptr)&&!releases&&!drains);
 reset();drain_failure=true;
 assert(!CompleteVulkanGen5SuspendPoint(nullptr,nullptr,nullptr));
 reset();g_pending_colors.active=true;route=Gen5DeferOutputResult::Fallback;release_failure=true;
 assert(!CompleteVulkanGen5SuspendPoint(nullptr,nullptr,nullptr));
 reset();g_pending_colors.active=true;route=Gen5DeferOutputResult::Fallback;publication_failure=true;
 assert(!CompleteVulkanGen5SuspendPoint(nullptr,nullptr,nullptr)&&!drains);
 reset();g_presenter.permanently_failed=true;
 assert(!CompleteVulkanGen5SuspendPoint(nullptr,nullptr,nullptr)&&!drains);
 reset();g_presenter.device=0;
 assert(CompleteVulkanGen5SuspendPoint(nullptr,nullptr,nullptr)&&!drains);
 for(unsigned live=0;live<4;++live){reset();g_presenter.device=0;
  if(live==0)g_pending_colors.active=true;
  if(live==1)g_presenter.deferred_draws.push_back(1);
  if(live==2)g_presenter.early_draw_submission.accepted=true;
  if(live==3)g_presenter.queued_draw_count=1;
  assert(!CompleteVulkanGen5SuspendPoint(nullptr,nullptr,nullptr)&&!drains);}
}
''')


if __name__ == '__main__':
    unittest.main()
