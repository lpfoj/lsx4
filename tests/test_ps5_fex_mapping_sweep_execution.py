"""Real PS5 FEX snapshot/delta algorithms versus their former exact oracle."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5FexMappingSweep(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_snapshot_sweep_is_exact_for_overlaps_hle_holes_and_permissions(self):
        source = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        contract = (ROOT/'src/executor/ps5_desktop/fex_contract.cpp').read_text()
        api = (ROOT/'src/executor/ps5_desktop/runtime_api.h').as_posix()
        abi = (ROOT/'src/executor/fex_backend_abi_v3.h').as_posix()
        storage = execution.block(source, 'struct Ps5FexEntryStorage {')+';'
        functions = '\n'.join(execution.block(source, name) for name in (
            'bool RangeIsRepresentable(', 'std::uint32_t Ps5ProtectionToPosix(',
            'std::uint32_t Ps5FexRangeFlags(', 'bool BuildPs5FexEntryStorage('))
        cookie = execution.block(contract, 'std::uint64_t StableRangeCookie(')
        self.execute(f'#include "{api}"\n#include "{abi}"\n' + r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdint>
#include <limits>
#include <mutex>
#include <random>
#include <string>
#include <vector>
constexpr uint32_t PROT_READ=1,PROT_WRITE=2,PROT_EXEC=4;
constexpr size_t Ps5HleStubSize=0x100,Ps5HleSlabSize=0x400000;
uint64_t g_ps5_fex_range_generation=11;
struct RegisteredMapping {uint64_t address{},byte_count{};uint32_t protection{};std::string label;};
struct Registry {std::vector<RegisteredMapping> values;
 size_t Size(){return values.size();}uint64_t Generation(){return 17;}uint64_t ExecutableGeneration(){return 23;}
 template<class F>void ForEach(F f){for(auto& v:values)f(v);}
};
struct Runtime {std::mutex mutex;bool initialized=true;Registry mappings;void*hle_slab{};uint64_t hle_slab_used{};}g_runtime;
namespace Executor::Ps5Fex {
''' + cookie + '\n}\n' + storage + '\n' + functions + r'''
std::vector<Lsx4FexMappedSegmentV5> old_oracle(){
 std::vector<uint64_t>b;for(auto&m:g_runtime.mappings.values){b.push_back(m.address);b.push_back(m.address+m.byte_count);}
 std::sort(b.begin(),b.end());b.erase(std::unique(b.begin(),b.end()),b.end());
 struct Range{uint64_t address,size;uint32_t protection;bool hle;};std::vector<Range>ranges;
 for(size_t i=1;i<b.size();++i){auto begin=b[i-1],end=b[i];uint32_t protection=0;bool hle=false;
  for(auto&m:g_runtime.mappings.values)if(begin>=m.address&&end<=m.address+m.byte_count){
   protection|=Ps5ProtectionToPosix(m.protection);hle|=m.label=="ps5-hle-thunks";
  }
  if(!protection)continue;
  if(!ranges.empty()&&!hle&&ranges.back().address+ranges.back().size==begin&&ranges.back().protection==protection&&ranges.back().hle==hle)ranges.back().size+=end-begin;
  else ranges.push_back({begin,end-begin,protection,hle});
 }
 std::vector<Lsx4FexMappedSegmentV5>out;
 for(auto&r:ranges){auto flags=Ps5FexRangeFlags(r.protection);if(r.hle)flags|=LSX4_FEX_RANGE_HLE_TRAMPOLINE;
  out.push_back({r.address,r.size,Executor::Ps5Fex::StableRangeCookie(r.address,r.size,r.protection,flags),r.protection,flags});
 }return out;
}
template<class A,class B>bool same(const A&a,const B&b){return a.address==b.address&&a.size==b.size&&a.protection==b.protection&&a.range_cookie==b.range_cookie&&a.range_flags==b.range_flags;}
void check(){Ps5FexEntryStorage actual;std::string error;assert(BuildPs5FexEntryStorage(actual,error));
 const auto expected=old_oracle();assert(actual.segments.size()==expected.size());size_t executable=0;
 for(size_t i=0;i<expected.size();++i){assert(same(actual.segments[i],expected[i]));
  if(expected[i].range_flags&LSX4_FEX_RANGE_EXECUTABLE){assert(same(actual.executable_ranges.at(executable++),expected[i]));}}
 assert(executable==actual.executable_ranges.size());assert(actual.mapping_generation==17&&actual.executable_mapping_generation==23);
 assert(actual.range_snapshot.generation==11&&actual.range_snapshot.range_count==executable);
 assert(actual.range_snapshot.ranges==(executable?actual.executable_ranges.data():nullptr));
}
int main(){
 auto&v=g_runtime.mappings.values;
 v={{0x10000,0x4000,1,"r"},{0x11000,0x1000,2,"w"},{0x12000,0x500,4,"x"},
    {0x14000,0x1000,1,"touch"},{0x20000,0x1000,0,"hole"}};check();
 std::mt19937_64 rng(0x505335);
 for(unsigned trial=0;trial<250;++trial){v.clear();g_runtime.hle_slab=reinterpret_cast<void*>(0x80000);g_runtime.hle_slab_used=16*Ps5HleStubSize;
  for(unsigned i=0;i<16;++i)v.push_back({0x80000+i*Ps5HleStubSize,Ps5HleStubSize,5,"ps5-hle-thunks"});
  // Non-HLE overlays may split a thunk, add W or duplicate ownership.
  for(unsigned i=0;i<60;++i)v.push_back({0x7e000+(rng()%80)*0x80,(1+rng()%32)*0x80,uint32_t(rng()%8),"overlap"});
  std::shuffle(v.begin(),v.end(),rng);check();
 }
 // Real-sized thunk sets plus many touching data ranges, including zero rights.
 v.clear();g_runtime.hle_slab=reinterpret_cast<void*>(0x80000);g_runtime.hle_slab_used=2048*Ps5HleStubSize;
 for(unsigned i=0;i<2048;++i){v.push_back({0x80000+i*Ps5HleStubSize,Ps5HleStubSize,5,"ps5-hle-thunks"});v.push_back({0x10000000+i*0x1000ULL,0x1000,uint32_t(i%8),"data"});}check();
 Ps5FexEntryStorage actual;std::string error;
 v.pop_back();v.pop_back();assert(!BuildPs5FexEntryStorage(actual,error)); // missing HLE slot
 g_runtime.hle_slab_used=0;g_runtime.hle_slab=nullptr;v={{0x10000,0,1,"invalid"}};
 assert(!BuildPs5FexEntryStorage(actual,error));
 g_runtime.initialized=false;assert(!BuildPs5FexEntryStorage(actual,error));
}
''')

    def test_delta_merge_is_exact_and_general_fallback_retained(self):
        source = (ROOT/'src/executor/ps5_desktop/fex_contract.cpp').read_text()
        function = execution.block(source, 'ExecutableRangeDelta PlanExecutableRangeUpdate(')
        abi = (ROOT/'src/executor/fex_backend_abi_v3.h').as_posix()
        self.execute(f'#include "{abi}"\n' + r'''
#include <algorithm>
#include <cassert>
#include <random>
#include <span>
#include <vector>
struct ExecutableRangeDelta {std::vector<Lsx4FexExecutableRangeV5>removed,added;};
''' + function + r'''
bool same(const auto&a,const auto&b){return a.address==b.address&&a.size==b.size&&a.range_cookie==b.range_cookie&&a.protection==b.protection&&a.range_flags==b.range_flags;}
void check(const auto&p,const auto&c){auto actual=PlanExecutableRangeUpdate(p,c);ExecutableRangeDelta ref;
 for(auto&a:p)if(std::ranges::none_of(c,[&](auto&b){return same(a,b);}))ref.removed.push_back(a);
 for(auto&a:c)if(std::ranges::none_of(p,[&](auto&b){return same(a,b);}))ref.added.push_back(a);
 assert(actual.removed.size()==ref.removed.size()&&actual.added.size()==ref.added.size());
 for(size_t i=0;i<ref.removed.size();++i)assert(same(actual.removed[i],ref.removed[i]));
 for(size_t i=0;i<ref.added.size();++i)assert(same(actual.added[i],ref.added[i]));
}
int main(){std::mt19937_64 rng(77);std::vector<Lsx4FexExecutableRangeV5>p,c;
 check(p,c);
 for(unsigned trial=0;trial<400;++trial){p.clear();c.clear();
  for(unsigned i=0;i<80;++i){Lsx4FexExecutableRangeV5 a{0x10000+i*0x1000ULL,0x1000,1,5,1};if(rng()%3)p.push_back(a);
   if(rng()%3){if(rng()%5==0){a.range_cookie+=rng()%4;a.protection=uint32_t(rng()%8);a.range_flags=uint32_t(rng()%16);a.size=1+rng()%4096;}c.push_back(a);}}
  check(p,c);std::shuffle(p.begin(),p.end(),rng);std::shuffle(c.begin(),c.end(),rng);check(p,c);
  if(!p.empty())p.push_back(p.front());if(!c.empty())c.push_back(c.front());check(p,c);
 }
 for(unsigned i=0;i<4096;++i)p.push_back({0x1000000+i*0x1000ULL,0x1000,1,5,1});
 std::sort(p.begin(),p.end(),[](auto&a,auto&b){return a.address<b.address;});
 p.erase(std::unique(p.begin(),p.end(),[](auto&a,auto&b){return a.address==b.address;}),p.end());c=p;check(p,c);
}
''')

    def test_locked_generation_recheck_precedes_snapshot_and_keeps_invalidation(self):
        source = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        function = execution.block(source, 'bool SynchronizePs5FexExecutableRangesLocked(std::string& error) {')
        self.assertLess(function.index('g_runtime.mappings.ExecutableGeneration() == published'),
                        function.index('BuildPs5FexEntryStorage'))
        self.assertIn('published != 0', function)
        for guard in ('invalidate_executable_ranges_v5', 'bulk_register_executable_ranges_v5',
                      'LSX4_FEX_RANGE_INVALIDATE_TRANSLATIONS', 'LSX4_FEX_RANGE_REMOVE_REGISTRATIONS',
                      'next_generation <= generation'):
            self.assertIn(guard, function)


if __name__ == '__main__':
    unittest.main()
