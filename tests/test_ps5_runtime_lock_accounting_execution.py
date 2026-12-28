"""Private bounded lock observation keeps the original acquisition and lifetime."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'src/executor/ps5_desktop'

class RuntimeLockAccounting(unittest.TestCase):
    execute=support.ExactSnapshotRetry.execute

    def test_actual_lookup_off_reads_no_clock_and_on_records_original_blocking_lock(self):
        text=(SRC/'runtime_api.cpp').read_text()
        lookup=support.block(text,'std::shared_ptr<GuestMutex> FindOrCreateGuestMutex(')
        self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#define LSX4_PS5_LOCK_STAGE_DIAGNOSTIC 1
#define __ANDROID__ 1
'''+'#include "'+(SRC/'ps5_stage_accounting_runtime.h').as_posix()+'"\n'+r'''
#include <cassert>
#include <chrono>
#include <map>
#include <memory>
#include <mutex>
#include <thread>
'''+'#include "'+(SRC/'gen5_object_lookup_cache.h').as_posix()+'"\n'+r'''
namespace Lsx4::Ps5Desktop {
extern "C" {Ps5StageAccountingState g_ps5_stage_accounting;}
std::atomic<uint64_t> clockReads{};
Ps5StageStamp Ps5ReadStageAccountingClock()noexcept{
 auto n=clockReads.fetch_add(1)+1;
 return {uint64_t(std::chrono::steady_clock::now().time_since_epoch().count()),n,1,true};}
}
using namespace Lsx4::Ps5Desktop;
struct GuestMutex{unsigned identity=17;};
struct Runtime{std::mutex mutex;std::atomic<bool> shutdown_requested{};std::map<uint64_t,std::shared_ptr<GuestMutex>> guest_mutexes;}g_runtime;
Gen5ObjectLookupEpoch g_ps5_mutex_lookup_epoch;std::atomic<bool> g_ps5_mutex_lookup_cache_selected{};
bool GuestCopyLeaseEnabled(){return false;}
struct GuestMappingRegistry{static void BeginCopy(){}static void EndCopy(){}};
constexpr unsigned LSX4_PS5_GUEST_READ=1,ANDROID_LOG_INFO=1;
bool HasFastCachedAccess(uint64_t,size_t,unsigned){return false;}
template<class...T>int __android_log_print(T...){return 0;}
uint64_t pointer{};
bool GuestReadU64Locked(uint64_t,uint64_t&out){out=pointer;return true;}
''' + lookup + r'''
int main(){
 assert(!FindOrCreateGuestMutex(0));
 auto first=FindOrCreateGuestMutex(40);assert(first&&first->identity==17&&clockReads==0);
 g_runtime.guest_mutexes[80]=first;pointer=80;
 assert(FindOrCreateGuestMutex(41)==first&&clockReads==0);
 Ps5SetStageAccountingSelection(true);Ps5ArmStageAccountingAtDcb();assert(clockReads==1);
 g_runtime.mutex.lock();std::shared_ptr<GuestMutex> observed;
 std::thread caller([&]{observed=FindOrCreateGuestMutex(41);});
 while(clockReads.load()<2)std::this_thread::yield();
 // The actual production acquisition must still wait for the original mutex.
 std::this_thread::sleep_for(std::chrono::milliseconds(2));
 g_runtime.mutex.unlock();caller.join();assert(observed==first&&clockReads==3);
 auto data=g_ps5_stage_accounting.accounting.Read();
 auto& row=data.keys[size_t(Ps5StageKey::RuntimeMetadataAdmission)];
 assert(row.admitted==1&&row.completed==1&&!row.open&&row.wall_ns>0);
 assert(data.keys[size_t(Ps5StageKey::GpuCopyAdmission)].admitted==0);
 Ps5SetStageAccountingSelection(false);auto count=clockReads.load();
 assert(FindOrCreateGuestMutex(41)==first&&clockReads==count);
}
''')

    def test_only_private_build_adds_observation_not_a_different_lock_or_wait(self):
        text=(SRC/'runtime_api.cpp').read_text()
        lookup=support.block(text,'std::shared_ptr<GuestMutex> FindOrCreateGuestMutex(')
        self.assertIn('const std::lock_guard lock{g_runtime.mutex};',lookup)
        self.assertLess(lookup.index('Ps5StageScope metadata_admission'),lookup.index('const std::lock_guard'))
        self.assertGreater(lookup.index('metadata_admission.Finish()'),lookup.index('const std::lock_guard'))
        self.assertIn('#if defined(__ANDROID__) && defined(LSX4_PS5_LOCK_STAGE_DIAGNOSTIC)',lookup)
        for name in ('static bool CompareRetained(', 'static bool CompareRetainedWindow('):
            body=support.block(text,name)
            self.assertLess(body.index('Ps5StageScope copy_admission'),body.index('const std::lock_guard copy_lock'))
            self.assertLess(body.index('copy_admission.Finish()'),body.index('Ps5StageScope metadata_admission'))
            self.assertLess(body.index('Ps5StageScope metadata_admission'),body.index('std::unique_lock lock'))
            self.assertGreater(body.index('metadata_admission.Finish()'),body.index('std::unique_lock lock'))
        recipe=(ROOT/'tools/build_own_ps5_control.py').read_text()
        self.assertIn("if sys.argv[1] in ('r90', 'r91', 'r92'):",recipe)
        self.assertIn("if name=='runtime_api':",recipe)

if __name__=='__main__':unittest.main()
