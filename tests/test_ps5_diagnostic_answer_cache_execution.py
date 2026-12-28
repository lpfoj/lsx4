"""Adversarial pointer collisions, real refresh and production strict-title wiring."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT=Path(__file__).resolve().parents[1]
HEADER=ROOT/'src/executor/ps5_desktop/gen5_diagnostic_answer_cache.h'


class DiagnosticAnswerCache(unittest.TestCase):
    execute=support.ExactSnapshotRetry.execute

    def test_collisions_do_not_reopen_each_draw_or_confuse_true_and_false_answers(self):
        self.execute('#include "'+HEADER.as_posix()+'"\n'+r'''
#include <cassert>
#include <array>
#include <vector>
using namespace Lsx4::Ps5Desktop;
int main(){
 std::array<char,65536> storage{};std::vector<const char*> names;
 auto hash=[](const char*p){auto k=reinterpret_cast<uintptr_t>(p);return((k>>3)^(k>>11))&127;};
 for(size_t i=0;i<storage.size()&&names.size()<40;++i)
  if(hash(&storage[i])==hash(storage.data()))names.push_back(&storage[i]);
 assert(names.size()==40);unsigned loads{};bool flip{};
 auto loader=[&](const char*p){++loads;return bool((p-storage.data())&1)^flip;};
 Gen5DiagnosticAnswerCache<> cache;
 for(unsigned draw=0;draw<300;++draw)for(auto p:names)
  assert(cache.Resolve(p,100,loader)==bool((p-storage.data())&1));
 assert(loads==names.size());
 flip=true;for(auto p:names)assert(cache.Resolve(p,2099,loader)==bool((p-storage.data())&1));
 assert(loads==names.size());
 for(auto p:names)assert(cache.Resolve(p,2100,loader)!=bool((p-storage.data())&1));
 assert(loads==names.size()*2);
 // Capacity exhaustion remains bounded and never returns another key's value.
 Gen5DiagnosticAnswerCache<4> full;
 for(unsigned draw=0;draw<20;++draw)for(auto p:names)
  assert(full.Resolve(p,100,loader)!=bool((p-storage.data())&1));
 auto calls=loads;assert(!full.Resolve(nullptr,100,loader)&&loads==calls);
}
''')

    def test_production_function_keeps_strict_title_checks_and_default_off(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        body=support.block(source,'bool Ps5TitleScopedDiagnosticEnabled(const char* const marker_name)')
        uncached=support.block(source,'bool Ps5TitleScopedDiagnosticEnabledUncached(const char* const marker_name)')
        self.execute('#include "'+HEADER.as_posix()+'"\n'+r'''
#define LSX4_PS5_CLAUDE_MARKER_CACHE 1
#include <atomic>
#include <cassert>
#include <chrono>
#include <cstring>
#include <string>
#include <string_view>
using namespace Lsx4::Ps5Desktop;
std::atomic<bool>g_ps5_marker_title_ready{};std::string g_ps5_marker_title="PPSA28997";
bool hot{},global{},specific=true;unsigned reads{};
bool Ps5ClaudeHotPathSelected(){return hot;}
bool Ps5MarkerAppliesToTitle(const char*,std::string_view title){++reads;return title.empty()?global:specific;}
bool Ps5TitleScopedDiagnosticEnabledUncached(const char*);
''' + body + uncached + r'''
int main(){
 assert(!Ps5TitleScopedDiagnosticEnabled("diag-ps5-good")&&!reads);
 g_ps5_marker_title_ready=true;
 assert(!Ps5TitleScopedDiagnosticEnabled(nullptr));
 assert(!Ps5TitleScopedDiagnosticEnabled("diag-ps5-../escape"));
 assert(!Ps5TitleScopedDiagnosticEnabled("diag-ps5-..\\escape"));
 assert(!Ps5TitleScopedDiagnosticEnabled("other-prefix"));assert(!reads);
 assert(Ps5TitleScopedDiagnosticEnabled("diag-ps5-good")&&reads==2);
 assert(Ps5TitleScopedDiagnosticEnabled("diag-ps5-good")&&reads==4);
 global=true;assert(!Ps5TitleScopedDiagnosticEnabled("diag-ps5-good")&&reads==5);
 global=false;hot=true;
 auto* const name="diag-ps5-cached";
 assert(Ps5TitleScopedDiagnosticEnabled(name));auto count=reads;
 for(unsigned i=0;i<10000;++i)assert(Ps5TitleScopedDiagnosticEnabled(name));assert(reads==count);
 specific=false;assert(!Ps5TitleScopedDiagnosticEnabled("diag-ps5-denied"));
}
''')


if __name__=='__main__':unittest.main()
