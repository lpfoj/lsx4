"""Exercise the actual cold PIC binder, memo, isolation, concurrency and lifetime."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]

class IndirectMemo(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_real_binder_reuses_owned_edges_without_reusing_source_identity(self):
        source = (ROOT/'src/executor/dynamic_translation/retiring_execution_core.cpp').read_text()
        fanout = execution.block(source, 'struct alignas(64) IndirectEdgeFanout')+';'
        begin = source.rfind('OutboundEdgeState* BindIndirectEdgeFanout(', 0,
                            source.index('const std::uint64_t guest_target) noexcept'))
        binder = execution.block(source[begin:], 'OutboundEdgeState* BindIndirectEdgeFanout(')
        header = (ROOT/'src/executor/dynamic_translation/ps5_indirect_edge_memo.h').as_posix()
        self.execute(r'''
#define LSX4_PS5_DESKTOP_PATH 1
#include <atomic>
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <mutex>
#include <thread>
#include <type_traits>
#include <vector>
''' + f'#include "{header}"\n' + r'''
using namespace Executor::Jit;
enum class LocalJitTier { Tier0, Tier1 };
struct PublishedCodeWitness {};
struct OutboundEdgeState {
 uint64_t guest_rip, source_rip; bool resident=false, cached=false;
 const PublishedCodeWitness* witness=nullptr; uint32_t revision=0;
 LocalJitTier tier=LocalJitTier::Tier0; std::atomic<uint64_t> target{1};
 OutboundEdgeState(uint64_t rip,uint64_t source):guest_rip(rip),source_rip(source){}
};
struct RetiringTranslationRuntime {
 std::mutex mutex; std::vector<std::unique_ptr<OutboundEdgeState>> edges;
 OutboundEdgeState* CreateOutboundEdge(uint64_t rip,uint64_t source,bool){
  std::lock_guard lock(mutex); edges.push_back(std::make_unique<OutboundEdgeState>(rip,source));return edges.back().get();
 }
 void ConfigureOutboundEdgeEntryConvention(OutboundEdgeState*e,bool resident,bool cached){e->resident=resident;e->cached=cached;}
 void ConfigureOutboundEdgeSourceIdentity(OutboundEdgeState*e,const PublishedCodeWitness*w,uint32_t r,LocalJitTier t){e->witness=w;e->revision=r;e->tier=t;}
};
std::atomic<bool> enabled{false};
bool JitPs5IndirectEdgeReuseEnabled(){return enabled.load();}
constexpr uint64_t hle=0x7000000000ULL;
bool IsDirectHleBoundary(uint64_t rip){return rip==hle;}
std::atomic<uint64_t> g_jit_indirect_pic_bind_calls{},g_ps5_indirect_edge_memo_hits{},g_ps5_indirect_edge_memo_allocations{};
''' + fanout + binder + r'''
static_assert(std::is_standard_layout_v<IndirectEdgeFanout>);
static_assert(sizeof(IndirectEdgeFanout)==256);
static_assert(offsetof(IndirectEdgeFanout,way_count)==0x10);
static_assert(offsetof(IndirectEdgeFanout,hot_ways)==0x18);
static_assert(offsetof(IndirectEdgeFanout,ways)==0x28);
static_assert(offsetof(IndirectEdgeFanout,active)==0xb0);
static_assert(offsetof(IndirectEdgeFanout,carries_static_gpr_cache)==0xb5);
int main(){
 RetiringTranslationRuntime owner;
 const auto rip=[](unsigned n){return uint64_t(0x920000000ULL+0x100*n);};
 IndirectEdgeFanout control(&owner,0x123);
 for(unsigned round=0;round<10;++round)for(unsigned n=0;n<32;++n)assert(BindIndirectEdgeFanout(&control,rip(n)));
 assert(owner.edges.size()>32); // Original small-way cache really churns.
 const size_t before=owner.edges.size();enabled=true;
 PublishedCodeWitness witness;
 IndirectEdgeFanout site(&owner,0x123,false,true,true);
 site.source_witness=&witness;site.source_revision=19;site.source_tier=LocalJitTier::Tier1;
 std::array<OutboundEdgeState*,32> expected{};
 for(unsigned round=0;round<100;++round)for(unsigned n=0;n<32;++n){
  auto*edge=BindIndirectEdgeFanout(&site,rip(n));assert(edge);
  if(round==0)expected[n]=edge;else assert(edge==expected[n]);
  assert(edge->source_rip==0x123 && edge->resident && edge->cached);
  assert(edge->witness==&witness && edge->revision==19 && edge->tier==LocalJitTier::Tier1);
 }
 assert(owner.edges.size()==before+32 && g_ps5_indirect_edge_memo_hits>100);
 // Directory publication/withdrawal changes the SAME edge, not a cached code pointer.
 expected[0]->target=0;assert(BindIndirectEdgeFanout(&site,rip(0))->target==0);
 expected[0]->target=55;assert(BindIndirectEdgeFanout(&site,rip(0))->target==55);
 const auto allocated=owner.edges.size();
 for(auto bad:{uint64_t(0),uint64_t(1ULL<<40),hle})assert(!BindIndirectEdgeFanout(&site,bad));
 assert(owner.edges.size()==allocated);
 site.Retire();assert(!BindIndirectEdgeFanout(&site,rip(0)));
 assert(expected[0]->target==55); // Retiring a site cannot free directory-owned edges.
 IndirectEdgeFanout new_revision(&owner,0x123);
 new_revision.source_revision=20;
 auto*new_edge=BindIndirectEdgeFanout(&new_revision,rip(0));
 assert(new_edge!=expected[0] && new_edge->revision==20 && !new_edge->resident);
 RetiringTranslationRuntime other;
 IndirectEdgeFanout other_site(&other,0x123);
 assert(BindIndirectEdgeFanout(&other_site,rip(0))!=new_edge);
 // Multiple cold callers must attach only one edge per source+target.
 IndirectEdgeFanout concurrent(&owner,0x999);
 const auto concurrent_before=owner.edges.size();
 std::vector<std::thread> threads;
 for(unsigned worker=0;worker<8;++worker)threads.emplace_back([&,worker]{
  for(unsigned round=0;round<100;++round)for(unsigned n=0;n<64;++n)
   assert(BindIndirectEdgeFanout(&concurrent,rip((n+worker)%64)));
 });
 for(auto&thread:threads)thread.join();
 assert(owner.edges.size()==concurrent_before+64);
 // Bounded index does not overwrite old ownership or turn full/failure into fake success.
 Ps5LazyIndirectEdgeMemo<OutboundEdgeState,4> small;
 bool reused=true;unsigned calls=0;
 auto make=[&](uint64_t r){return [&,r]{++calls;return owner.CreateOutboundEdge(r,7,false);};};
 assert(!small.FindOrCreate(rip(100),[]{return (OutboundEdgeState*)nullptr;},reused));
 assert(!reused);
 try{small.FindOrCreate(rip(100),[]()->OutboundEdgeState*{throw 1;},reused);assert(false);}catch(int){}
 std::array<OutboundEdgeState*,4> first{};
 for(unsigned n=0;n<4;++n)first[n]=small.FindOrCreate(rip(100+n),make(rip(100+n)),reused);
 for(unsigned n=0;n<4;++n)assert(small.FindOrCreate(rip(100+n),make(rip(100+n)),reused)==first[n] && reused);
 auto*overflow=small.FindOrCreate(rip(200),make(rip(200)),reused);assert(overflow && !reused && calls==5);
 assert(small.FindOrCreate(rip(100),make(rip(100)),reused)==first[0] && reused);
}
''')

    def test_default_scope_and_ps4_preprocessor_boundary(self):
        core = (ROOT/'src/executor/dynamic_translation/retiring_execution_core.cpp').read_text()
        runtime = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        feature = execution.block(runtime, 'extern "C" bool executor_lsx4_ps5_runtime_indirect_edge_reuse_enabled()')
        self.assertIn('g_ps5_marker_title_ready.load', feature)
        self.assertIn('Ps5TitleScopedDiagnosticEnabled(', feature)
        self.assertIn('"diag-ps5-indirect-edge-reuse-scoped"', feature)
        self.assertIn('#if defined(LSX4_PS5_DESKTOP_PATH)\n    // Appended:', core)
        self.assertIn('#else\n        resolved = site->owner->CreateOutboundEdge(', core)

        self.assertIn('generic_gpr_cache_eligible = false;', core)

if __name__ == '__main__': unittest.main()
