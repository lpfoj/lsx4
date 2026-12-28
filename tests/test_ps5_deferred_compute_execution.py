"""Execute the real pending-attachment memory boundary; never mock its policy."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
PRESENTER = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'


class DeferredCompute(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_attachment_gate_is_independent_scoped_and_default_off(self):
        source = PRESENTER.read_text(encoding='utf-8')
        gate = execution.block(source, 'bool DeferredGen5ColorsEnabled()')
        self.execute(r'''
#define __ANDROID__ 1
#include <cassert>
#include <filesystem>
#include <string>
bool independent=false,scoped=false;
std::string g_pipeline_cache_root="nonexistent-ps5-scoped-gate-fixture";
bool Ps5IndependentComputeDiagnosticEnabled(){return independent;}
bool Ps5TitleScopedDiagnosticEnabled(const char* marker){
 assert(std::string(marker)=="diag-ps5-deferred-colors-scoped");return scoped;
}
''' + gate + r'''
int main(){
 assert(!DeferredGen5ColorsEnabled());
 scoped=true;assert(DeferredGen5ColorsEnabled()&&!independent);
 scoped=false;assert(!DeferredGen5ColorsEnabled());
 independent=true;assert(DeferredGen5ColorsEnabled());
 independent=false;assert(!DeferredGen5ColorsEnabled());
}
''')

    def test_memory_dependencies_and_failed_publication(self):
        source = PRESENTER.read_text(encoding='utf-8')
        names = ('bool Gen5PendingColorsOverlap(', 'bool Gen5PendingAwareRead(void* const',
                 'bool Gen5PendingWriteConflict(', 'bool Gen5PendingAwareWrite(void* const',
                 'bool Gen5PendingAwareFill(void* const')
        functions = '\n'.join(execution.block(source, name) for name in names)
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <cstddef>
#include <vector>
using VulkanGen5ReadBytes = bool(*)(void*,uint64_t,void*,size_t);
using VulkanGen5WriteBytes = bool(*)(void*,uint64_t,const void*,size_t);
using VulkanGen5FillBytes = bool(*)(void*,uint64_t,const void*,size_t,size_t);
struct Gen5PendingAwareMemory {
 VulkanGen5ReadBytes read; VulkanGen5WriteBytes write; VulkanGen5FillBytes fill; void* context;
};
struct Color {uint64_t address{},guest_size{};};
struct Pending {
 bool active=true,dirty=true,stale=false,depth=true;
 unsigned mask=1; std::array<Color,8> slots{{{100,20}}};
 std::array<uint64_t,2> depth_addresses{200,250},depth_guest_sizes{10,5};
 uint64_t htile_address=300,htile_bytes=4,stale_events=0;
} g_pending_colors;
int g_presenter=0; bool publish_ok=true; std::vector<int> events;
void BreakVulkanGen5DrawRun(uint32_t) {}
bool PublishGen5PendingColorsLocked(int&,VulkanGen5ReadBytes,VulkanGen5WriteBytes,void*) {
 events.push_back(1);
 if (publish_ok) g_pending_colors.dirty=false;
 return publish_ok;
}
bool Read(void*,uint64_t,void*,size_t){events.push_back(2);return true;}
bool Write(void*,uint64_t,const void*,size_t){events.push_back(3);return true;}
bool Fill(void*,uint64_t,const void*,size_t,size_t){events.push_back(4);return true;}
''' + functions + r'''
int main() {
 Gen5PendingAwareMemory memory{Read,Write,Fill,nullptr}; int value=0;
 for(auto [address,size]:std::array<std::array<uint64_t,2>,8>{{{99,1},{120,1},{150,10},
    {199,1},{210,40},{255,45},{304,1},{100,0}}})
   assert(!Gen5PendingColorsOverlap(address,size));
 for(auto [address,size]:std::array<std::array<uint64_t,2>,8>{{{99,2},{119,1},{110,15},
    {199,2},{250,1},{299,2},{300,4},{UINT64_MAX-3,8}}})
   assert(Gen5PendingColorsOverlap(address,size));
 // Disjoint async compute must leave GPU attachments resident and dirty.
 assert(Gen5PendingAwareRead(&memory,400,&value,4));
 assert(Gen5PendingAwareWrite(&memory,400,&value,4));
 assert((events==std::vector<int>{2,3}));
 assert(g_pending_colors.dirty && !g_pending_colors.stale);
 // Any aliased read sees publication BEFORE memory. Repeated reads don't republish.
 events.clear(); assert(Gen5PendingAwareRead(&memory,100,&value,4));
 assert(Gen5PendingAwareRead(&memory,200,&value,4));
 assert((events==std::vector<int>{1,2,2}));
 // A write publishes preserved bytes first, then invalidates adoption.
 g_pending_colors.dirty=true; events.clear();
 assert(Gen5PendingAwareWrite(&memory,250,&value,4));
 assert((events==std::vector<int>{1,3}));
 assert(g_pending_colors.stale && g_pending_colors.stale_events==1);
 // Failed GPU publication cannot be converted into successful stale memory access.
 g_pending_colors.stale=false; g_pending_colors.dirty=true; publish_ok=false;
 events.clear(); assert(!Gen5PendingAwareRead(&memory,100,&value,4));
 assert((events==std::vector<int>{1}));
 events.clear(); assert(!Gen5PendingAwareWrite(&memory,100,&value,4));
 assert((events==std::vector<int>{1}) && !g_pending_colors.stale);
 events.clear(); assert(!Gen5PendingAwareFill(&memory,300,&value,4,4));
 assert((events==std::vector<int>{1}));
 publish_ok=true; events.clear(); assert(Gen5PendingAwareFill(&memory,300,&value,4,4));
 assert((events==std::vector<int>{1,4}) && g_pending_colors.stale);
}
''')

    def test_both_compute_consumers_hold_presenter_lock(self):
        source = PRESENTER.read_text(encoding='utf-8')
        for name in ('bool ExecuteVulkanGen5ComputeBuffers(', 'bool ExecuteVulkanGen5ComputeImages('):
            body = execution.block(source, name)
            self.assertIn('native_ps5_layout && Ps5IndependentComputeDiagnosticEnabled()', body)
            legacy = execution.block(body, 'if (!independent_compute)')
            self.assertIn('FlushVulkanGen5DeferredColors(read_bytes, write_bytes, memory_context);', legacy)
            lock = body.index('const std::lock_guard lock{g_mutex};')
            bind = body.index('read_bytes = &Gen5PendingAwareRead;')
            self.assertLess(lock, bind)
            self.assertLess(body.index('Gen5ComputeFallbackPublication fallback_publication'), lock)
            self.assertIn('fallback_publication.completed = copied;', body)
            self.assertIn('write_bytes = &Gen5PendingAwareWrite;', body[bind:])
            self.assertIn('memory_context = &pending_memory;', body[bind:])
            self.assertIn('SubmitCommandBuffersAndRetire(', body)
        runtime = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        publication = execution.block(source, 'bool PublishGen5PendingColorsLocked(')
        self.assertGreater(publication.index('pending.dirty = false;'),
                           publication.index('if (!published)'))
        gate = execution.block(runtime, 'bool Ps5IndependentComputeDiagnosticEnabled()')
        self.assertIn('!g_ps5_marker_title_ready.load', gate)
        self.assertIn('!Ps5MarkerAppliesToTitle(marker, {})', gate)
        self.assertIn('Ps5MarkerAppliesToTitle(marker, g_ps5_marker_title)', gate)
        self.assertIn('FlushDeferredGen5Colors();', runtime)

    def test_cpu_fallback_always_sees_publication_after_unlock(self):
        source = PRESENTER.read_text(encoding='utf-8')
        guard = execution.block(source, 'struct Gen5ComputeFallbackPublication') + ';'
        self.execute(r'''
#include <cassert>
#include <cstdint>
using VulkanGen5ReadBytes=int; using VulkanGen5WriteBytes=int;
bool locked=false; int flushes=0;
void BreakVulkanGen5DrawRun(uint32_t){}
void FlushVulkanGen5DeferredColors(int,int,void*){assert(!locked);++flushes;}
struct Lock{Lock(){locked=true;}~Lock(){locked=false;}};
''' + guard + r'''
void run(bool enabled,bool admitted,bool completed) {
 Gen5ComputeFallbackPublication guard{enabled,false,0,0,nullptr};
 if(!admitted)return;
 Lock lock;
 guard.completed=completed;
}
int main(){
 run(true,false,false);assert(flushes==1);
 run(true,true,false);assert(flushes==2);
 run(true,true,true);assert(flushes==2);
 run(false,true,false);assert(flushes==2);
}
''')


if __name__ == '__main__':
    unittest.main()
