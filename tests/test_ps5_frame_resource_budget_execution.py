"""Qualified frame-wide credit policy, keeping old constructors and pins intact."""
import pathlib
import unittest
from tests import test_ps5_graphics_pipeline_bundle_cache_execution as compiler


class FrameResourceBudget(unittest.TestCase):
    execute=compiler.GraphicsPipelineBundleCache.execute

    def test_physical_memory_admission_and_previous_limits(self):
        self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#include "gen5_frame_resource_budget.h"
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 constexpr uint64_t G=UINT64_C(1024)*1024*1024;
 for(auto [total,available]:{std::pair{0ull,0ull},std::pair{8*G,6*G},std::pair{16*G,13*G},std::pair{24*G,11*G},std::pair{24*G,25*G}}){
  auto p=Gen5FrameResourceBudget::Select(true,total,available);
  assert(!p.Qualified()&&p.ImageBytes()==128*1024u*1024u);
  assert(p.PublicationBytes()==320*1024u*1024u&&p.ReadbackBytes()==320*1024u*1024u);
  assert(p.AllocationBytes()==64u*1024*1024&&p.AllocationEntries()==32u);
 }
 auto off=Gen5FrameResourceBudget::Select(false,24*G,16*G);assert(!off.Qualified());
 auto on=Gen5FrameResourceBudget::Select(true,24*G,16*G);assert(on.Qualified());
 assert(on.ImageBytes()==512u*1024*1024&&on.PublicationBytes()==768u*1024*1024);
 assert(on.ReadbackBytes()==768u*1024*1024);
 assert(on.AllocationBytes()==256u*1024*1024&&on.AllocationEntries()==128u);
 assert(on.ImageBytes()+on.PublicationBytes()+on.ReadbackBytes()==2*G);
}
''',preamble='')

    def test_meminfo_unknown_malformed_duplicate_and_overflow_fail_closed(self):
        self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#include "gen5_frame_resource_budget.h"
#include <cassert>
#include <sstream>
using namespace Lsx4::Ps5Desktop;
int main(){
 const char* good="MemTotal: 25165824 kB\nMemAvailable: 16777216 kB\n";
 std::istringstream normal(good);assert(Gen5FrameResourceBudget::Parse(true,normal).Qualified());
 std::istringstream off(good);assert(!Gen5FrameResourceBudget::Parse(false,off).Qualified());
 for(auto s:{"", "MemTotal: 25165824 kB\n", "MemTotal: 25165824 kB\nMemAvailable: -16777216 kB\n",
  "MemTotal: 25165824 MB\nMemAvailable: 16777216 kB\n",
  "MemTotal: 25165824 kB\nMemTotal: 25165824 kB\nMemAvailable: 16777216 kB\n",
  "MemTotal: 18446744073709551615 kB\nMemAvailable: 16777216 kB\n",
  "MemTotal: 25165824 kB trailing\nMemAvailable: 16777216 kB\n"}){
  std::istringstream bad(s);assert(!Gen5FrameResourceBudget::Parse(true,bad).Qualified());
 }
}
''',preamble='')

    def test_legacy_limit_and_live_shared_owner_accounting_unchanged(self):
        self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#include "gen5_protected_sampled_cache.h"
#include <array>
#include <cassert>
using namespace Lsx4::Ps5Desktop;
struct Delete{void operator()(unsigned&)const{}};
using Cache=Gen5ProtectedSampledCache<unsigned,unsigned,Delete>;
int main(){
 constexpr size_t M=1024u*1024u;
 auto p=Gen5FrameResourceBudget::Select(true,24ull*1024*M,16ull*1024*M);
 Cache c;assert(c.BudgetLimit()==64*M&&!c.SetEmptyBudgetLimit(128*M+1));
 assert(!c.SetEmptyFrameBudget({})&&c.BudgetLimit()==64*M);
 assert(c.SetEmptyFrameBudget(p)&&c.BudgetLimit()==512*M);
 std::array<Cache::Reservation,8> owners;
 for(auto& o:owners){o=c.Reserve(1,1,64*M,{});assert(o);}
 assert(c.LiveBytes()==512*M&&!c.Reserve(1,1,1,{}));
 assert(!c.SetEmptyFrameBudget(p)&&!c.SetEmptyBudgetLimit(128*M));
 auto pin=owners[0];for(auto& o:owners)o.reset();
 assert(c.LiveBytes()==64*M&&!c.SetEmptyBudgetLimit(128*M));
 pin.reset();assert(!c.LiveBytes()&&!c.LiveOwners());
 assert(c.SetEmptyBudgetLimit(128*M)&&c.BudgetLimit()==128*M);
}
''',preamble='')

    def test_actual_runtime_and_renderer_require_complete_restart_scope(self):
        root=pathlib.Path(__file__).resolve().parents[1]/'src/executor/ps5_desktop'
        runtime=(root/'runtime_api.cpp').read_text()
        start=runtime.index('const auto frame_budget=')
        gate=runtime[start:runtime.index('const auto fixed_workspace_bytes',start)]
        for required in ('queued_boundary_budget&&exact_inherited_handoff',
                         'diag-ps5-reference-combat-flow-scoped',
                         'diag-ps5-reference-memory-combination-scoped'):
            self.assertIn(required,gate)
        presenter=(root/'vulkan_presenter.cpp').read_text()
        start=presenter.index('const auto frame_budget=')
        scope=presenter[start:presenter.index('if (presenter.reference_combat_flow && !g_gen5_native_batch)',start)]
        self.assertIn('presenter.reference_combat_flow&&',scope)
        self.assertIn('diag-ps5-reference-memory-combination-scoped',scope)
        self.assertIn('!presenter.independent_readback_pool',scope)
        self.assertIn('SetEmptyFrameBudget(frame_budget)',scope)


if __name__=='__main__':unittest.main()
