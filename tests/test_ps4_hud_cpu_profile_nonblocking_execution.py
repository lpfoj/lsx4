"""Execute actual CPU profile admission with a paused lock owner."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]


class HudProfileNonblocking(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_busy_profile_is_unavailable_without_fabricated_values(self):
        self.execute(r'''
#include <cassert>
#include <chrono>
#include <future>
#include "src/executor/cpu_tuning.h"
int main(){
 using namespace Executor::CpuTuning;
 auto current=PresetProfile(Preset::Compatibility);current.identity=319;
 SetForTesting(current);
 const auto expected=Get().identity;
 ProfileV1 out{};out.identity=713;
 std::unique_lock owner(ProfileMutex());
 auto query=std::async(std::launch::async,[&]{return TryGet(out);});
 assert(query.wait_for(std::chrono::milliseconds(150))==std::future_status::ready);
 assert(!query.get());assert(out.identity==713);
 owner.unlock();assert(TryGet(out));assert(out.identity==expected);
 assert(ProfileMutex().try_lock());ProfileMutex().unlock();
}
'''.replace('"src/executor/cpu_tuning.h"', '"'+(ROOT/'src/executor/cpu_tuning.h').as_posix()+'"'))

    def test_production_hud_checks_before_any_sampling(self):
        code=(ROOT/'src/executor/native_runtime_api.cpp').read_text()
        body=execution.block(code,'extern "C" int executor_lsx4_runtime_hud_stats(')
        self.assertLess(body.index('TryGet(cpu_profile)'),body.index('ReadTranslationCounters()'))
        self.assertNotIn('CpuTuning::Get()',body)
        self.assertIn('return -2;',body)


if __name__=='__main__':unittest.main()
