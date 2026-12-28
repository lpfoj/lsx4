"""Execute the real texture resolver against its chronological-search oracle."""
from pathlib import Path
import unittest

from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / 'src/executor/ps5_desktop/runtime_api.cpp'
HEADER = ROOT / 'src/executor/ps5_desktop/agc_preceding_target_index.h'


class PrecedingTargetIndex(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_real_resolver_matches_old_search_outputs_and_every_fresh_read(self):
        source = RUNTIME.read_text()
        resolver = execution.block(source, 'bool TryResolveAgcTextureDescriptor(')


        resolver = resolver.replace('std::ranges::contains(tables, address)',
                                    '(std::find(tables.begin(), tables.end(), address) != tables.end())')
        self.execute(HEADER.read_text() + r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cstring>
#include <map>
#include <span>
#include <tuple>
#include <vector>
using U = std::uint64_t;
struct AgcDiagnosticDraw {
 U render_target_address{}, texture_address{};
 std::uint32_t render_target_width{}, render_target_height{};
 std::uint32_t texture_width{}, texture_height{}, texture_tile_mode{}, texture_format{};
 std::array<std::uint32_t, 32> sh_ps_user_data{}, sh_export_user_data{},
  sh_gs_user_data{}, sh_es_user_data{}, sh_vs_user_data{};
};
std::map<U, std::vector<std::uint8_t>> memory;
std::vector<std::tuple<U,std::size_t,bool>> reads;
bool TryReadGuestBytes(U address, void* output, std::size_t size) {
 auto it=memory.upper_bound(address);bool ok=false;
 if(it!=memory.begin()) {--it;const U offset=address-it->first;
  ok=offset<=it->second.size() && size<=it->second.size()-offset;
  if(ok)std::memcpy(output,it->second.data()+offset,size);
 }
 reads.emplace_back(address,size,ok);return ok;
}
''' + resolver + r'''
using Lsx4::Ps5Desktop::AgcPrecedingTargetIndex;
constexpr U Table=0x100000;
void candidate(std::size_t offset,U address,unsigned width,unsigned height,
               unsigned format=0x38,unsigned tile=0) {
 std::uint32_t words[4]{std::uint32_t(address>>8),
  std::uint32_t((address>>40)&0xff)|(format<<20)|(((width-1)&3)<<30),
  ((width-1)>>2)|((height-1)<<14),tile<<20};
 std::memcpy(memory[Table].data()+offset*4,words,sizeof(words));
}
auto output(const AgcDiagnosticDraw& d) {
 return std::tuple{d.texture_address,d.texture_width,d.texture_height,
                   d.texture_tile_mode,d.texture_format};
}
AgcDiagnosticDraw input() {
 AgcDiagnosticDraw d{};d.render_target_address=0x900000;
 d.render_target_width=128;d.render_target_height=128;
 d.sh_ps_user_data[0]=std::uint32_t(Table);return d;
}
void compare(const AgcDiagnosticDraw& source,const std::vector<AgcDiagnosticDraw>& prior,
             const AgcPrecedingTargetIndex& index) {
 auto old=source,indexed=source;reads.clear();
 const bool before=TryResolveAgcTextureDescriptor(old,prior);
 const auto old_reads=reads;reads.clear();
 const bool after=TryResolveAgcTextureDescriptor(indexed,prior,&index);
 assert(before==after && output(old)==output(indexed));
 // Includes failed full-table reads and source probes: the index must never
 // become authority for guest bytes, permissions or fresh-byte visibility.
 assert(reads==old_reads);
}
void append(std::vector<AgcDiagnosticDraw>& prior,AgcPrecedingTargetIndex& index,
            U address,unsigned width,unsigned height) {
 AgcDiagnosticDraw d{};d.render_target_address=address;
 d.render_target_width=width;d.render_target_height=height;
 prior.push_back(d);assert(index.InsertFirst(address,width,height));
}
int main() {
 memory[Table].resize(0x400);memory[0x200000].resize(4);memory[0x300000].resize(4);
 AgcPrecedingTargetIndex index;std::vector<AgcDiagnosticDraw> prior;
 compare(input(),prior,index); // Empty/no valid descriptor.
 append(prior,index,0x200000,64,64);append(prior,index,0x200000,128,128);
 append(prior,index,0x300000,64,64);
 candidate(0,0x200000,64,64);candidate(8,0x300000,128,128);
 auto d=input();assert(TryResolveAgcTextureDescriptor(d,prior));
 assert(d.texture_address==0x200000); // FIRST duplicate extent, never newest.
 compare(input(),prior,index);
 // Mutation is re-read on the next call; no persistent descriptor-byte cache.
 candidate(0,0x300000,128,128);candidate(8,0x200000,64,64);compare(input(),prior,index);
 memory.erase(0x200000);compare(input(),prior,index); // Old preceding-target exception.
 memory[0x200000].resize(4);
 // Identical candidate scores retain table encounter order (strict >).
 AgcPrecedingTargetIndex ties;std::vector<AgcDiagnosticDraw> tied;
 append(tied,ties,0x200000,128,128);append(tied,ties,0x300000,128,128);
 candidate(0,0x300000,128,128);candidate(8,0x200000,128,128);
 d=input();assert(TryResolveAgcTextureDescriptor(d,tied,&ties));
 assert(d.texture_address==0x300000);compare(input(),tied,ties);
 // Deterministic randomized prefixes, duplicates, misses, invalid formats,
 // dimensions, unreadable sources, zero targets and vector reallocations.
 U random=0x45ba783912ULL;
 auto next=[&] {random^=random<<13;random^=random>>7;random^=random<<17;return random;};
 for(unsigned batch=0;batch<240;++batch) {
  AgcPrecedingTargetIndex local;std::vector<AgcDiagnosticDraw> draws;
  const unsigned count=unsigned(next()%96);
  for(unsigned i=0;i<count;++i) {
   const U address=(next()%20)*0x10000;const unsigned width=16u<<unsigned(next()%5);
   append(draws,local,address,width,16u<<unsigned(next()%5));
   const auto first=std::find_if(draws.begin(),draws.end(),[&](const auto& x) {
    return x.render_target_address==address;
   });
   const auto* found=local.Find(address);assert(found);
   assert(found->width==first->render_target_width && found->height==first->render_target_height);
  }
  memory.clear();memory[Table].resize(0x400);
  for(unsigned i=0;i<12;++i) {
   const U address=(next()%24)*0x10000;
   if(address!=Table && next()%3)memory[address].resize(4);
   const unsigned width=16u<<unsigned(next()%5),height=16u<<unsigned(next()%5);
   const unsigned formats[]{1,0x38,0xad,0xb5,0x47,0,0x111};
   const unsigned tiles[]{0,5,27,31};
   candidate(i*8,address,width,height,formats[next()%7],tiles[next()%4]);
  }
  compare(input(),draws,local);
 }
 // New batch starts empty even when an old batch knew this target.
 AgcPrecedingTargetIndex fresh;assert(!fresh.Find(0x200000));
}
''')

    def test_allocation_failure_can_fall_back_without_overwriting_first(self):
        self.execute(HEADER.read_text() + r'''
#include <cassert>
#include <cstdlib>
bool fail_next=false;
void* operator new(std::size_t bytes) {
 if(fail_next){fail_next=false;throw std::bad_alloc();}
 if(auto* value=std::malloc(bytes?bytes:1))return value;throw std::bad_alloc();
}
void operator delete(void* value) noexcept {std::free(value);}
void operator delete(void* value,std::size_t) noexcept {std::free(value);}
int main() {
 Lsx4::Ps5Desktop::AgcPrecedingTargetIndex index;
 assert(index.InsertFirst(17,64,32));assert(index.InsertFirst(17,999,888));
 assert(index.Find(17)->width==64 && index.Find(17)->height==32);
 fail_next=true;assert(!index.InsertFirst(18,128,64));
 assert(!fail_next && !index.Find(18) && index.Find(17)->width==64);
}
''')

    def test_exact_title_default_off_and_batch_scoped_wiring(self):
        source=RUNTIME.read_text()
        parser=execution.block(source,'bool Ps5MarkerAppliesToTitle(').replace(
            'std::fopen(path, "rb")','OpenMarker(path)')
        gate=execution.block(source,'bool Ps5TitleScopedDiagnosticEnabled(')
        selector=execution.block(source,'bool Ps5PrecedingTargetIndexSelected(')
        self.execute(r'''
#define __ANDROID__ 1
#define LSX4_PS5_DESKTOP_PATH 1
#include <atomic>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <string>
#include <string_view>
std::atomic<bool> g_ps5_marker_title_ready{false};
std::string g_ps5_marker_title="PPSA28997_00",content;
bool exists=false;unsigned opens=0;
FILE* OpenMarker(const char* path) {
 ++opens;assert(std::string(path)=="/data/user/0/app.lsx4.android/files/lsx4-home/diag-ps5-preceding-target-index-scoped");
 if(!exists)return nullptr;auto* file=std::tmpfile();assert(file);
 assert(std::fwrite(content.data(),1,content.size(),file)==content.size());std::rewind(file);return file;
}
''' + parser + '\nnamespace Lsx4::Ps5Desktop {\n'+gate+'\n}\n'+selector+r'''
int main() {
 content="PPSA28997";assert(!Ps5PrecedingTargetIndexSelected()&&opens==0);
 g_ps5_marker_title_ready=true;assert(!Ps5PrecedingTargetIndexSelected());
 exists=true;assert(Ps5PrecedingTargetIndexSelected());
 for(const char* value:{""," \t\r\n,;","PPSA289970","PPSA02929"}) {
  content=value;assert(!Ps5PrecedingTargetIndexSelected());
 }
 content="PPSA28997";
 for(const char* title:{"PPSA02929","PPSA03061","PPSA21564","CUSA03173",""}) {
  g_ps5_marker_title=title;assert(!Ps5PrecedingTargetIndexSelected());
 }
}
''')
        for defines in ('', '#define __ANDROID__ 1\n', '#define LSX4_PS5_DESKTOP_PATH 1\n'):
            self.execute(defines+'#include <cassert>\n'+selector+
                         '\nint main(){assert(!Ps5PrecedingTargetIndexSelected());}\n')
        resolver=execution.block(source,'bool TryResolveAgcTextureDescriptor(')
        self.assertNotIn('Ps5PrecedingTargetIndexSelected(',resolver)
        self.assertEqual(source.count('UseFullGen5Graphics() && Ps5PrecedingTargetIndexSelected()'),1)
        push=source.index('diagnostic_draws.push_back(diagnostic);')
        insert=source.index('preceding_target_index.InsertFirst(',push)
        self.assertLess(push,insert)
        self.assertIn('use_preceding_target_index ? &preceding_target_index : nullptr',source)
        cmake=(ROOT/'CMakeLists.txt').read_text()
        ps5=cmake.index('add_library(lsx4_executor_ps5_android')
        self.assertNotIn('agc_preceding_target_index.h',cmake[:ps5])
        self.assertNotIn('agc_preceding_target_index.h',
                         (ROOT/'src/executor/native_runtime_api.cpp').read_text())


if __name__=='__main__': unittest.main()
