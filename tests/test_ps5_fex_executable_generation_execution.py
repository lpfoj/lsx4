"""FEX executable dirtiness must include non-X overlays while general owners always advance."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]


class Ps5FexExecutableGeneration(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_real_registry_tracks_exact_executable_union_changes_conservatively(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        mapping=execution.block(source,'struct RegisteredMapping {')+';'
        registry=execution.block(source,'class GuestMappingRegistry {')+';'
        self.execute(r'''
#include <algorithm>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <limits>
#include <map>
#include <random>
#include <string>
#include <thread>
#include <utility>
#include <vector>
constexpr unsigned LSX4_PS5_GUEST_EXECUTE=4;
''' + mapping + '\n' + registry + r'''
using Segment=std::pair<unsigned,unsigned>;
auto executable_union(GuestMappingRegistry&r){
 std::vector<RegisteredMapping>maps;r.ForEach([&](auto&m){maps.push_back(m);});
 std::vector<unsigned>out(256);
 for(unsigned i=0;i<256;++i){unsigned rights=0;const uint64_t point=0x10000+i*0x100;
  for(auto&m:maps)if(m.address<=point&&point<m.address+m.byte_count)rights|=m.protection;
  if(rights&4)out[i]=rights;
 }return out;
}
int main(){GuestMappingRegistry r;
 auto gen=r.ExecutableGeneration(),owner=r.Generation();
 r.Insert({0x10000,0x4000,3,"data",false});
 assert(r.ExecutableGeneration()==gen&&r.Generation()>owner);
 r.Insert({0x18000,0x2000,5,"code",false});assert(r.ExecutableGeneration()>gen);gen=r.ExecutableGeneration();
 for(unsigned i=0;i<1000;++i){auto prior=r.Generation();r.Insert({0x300000+i*0x1000ULL,0x1000,3,"heap",false});assert(r.Generation()>prior);}
 assert(r.ExecutableGeneration()==gen);
 r.Insert({0x17000,0x1000,3,"touch-before",false});assert(r.ExecutableGeneration()==gen);
 r.Insert({0x1a000,0x1000,3,"touch-after",false});assert(r.ExecutableGeneration()==gen);
 r.Insert({0x18800,0x400,2,"non-X W overlay",false});assert(r.ExecutableGeneration()>gen);gen=r.ExecutableGeneration();
 assert(r.EraseExact(0x18800,0x400,false)==1&&r.ExecutableGeneration()>gen);gen=r.ExecutableGeneration();
 assert(r.EraseAt(0x18000,0x2000)==1&&r.ExecutableGeneration()>gen);gen=r.ExecutableGeneration();
 r.Insert({0x18800,0x400,3,"former code is data",false});assert(r.ExecutableGeneration()==gen);
 assert(r.EraseExact(0x18800,0x400,true)==0&&r.ExecutableGeneration()==gen);
 r.Clear();assert(r.ExecutableGeneration()>gen);
 // Fuzz every registry mutation against the observable X permission union.
 // Equal stamps MUST imply an identical union; false-positive dirtiness is safe.
 std::mt19937_64 rng(991);
 for(unsigned i=0;i<3000;++i){auto before=executable_union(r);auto old=r.ExecutableGeneration();
  const uint64_t start=0x10000+(rng()%240)*0x100,bytes=(1+rng()%16)*0x100;
  switch(rng()%8){
   case 0:r.Clear();break;
   case 1:case 2:r.EraseAt(start,bytes);break;
   case 3:case 4:r.EraseExact(start,bytes,bool(rng()%2));break;
   default:r.Insert({start,bytes,uint32_t(rng()%8),"random",bool(rng()%2)});break;
  }
  auto after=executable_union(r);if(old==r.ExecutableGeneration())assert(before==after);
 }
 // Find/owner-token behavior stays based on the independent GENERAL generation.
 r.Clear();r.Insert({0x50000,0x1000,3,"owner",false});auto*first=r.Find(0x50000,16,3);assert(first&&first->owner_token);
 const auto token=first->owner_token;gen=r.ExecutableGeneration();
 r.EraseAt(0x50000,0x1000);r.Insert({0x50000,0x1000,3,"replacement",false});
 assert(r.Find(0x50000,16,3)->owner_token>token&&r.ExecutableGeneration()==gen);
}
''')

    def test_only_fex_sync_consumes_executable_stamp_and_snapshot_is_locked(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        self.assertFalse('g_ps5_fex_published_mapping_generation' in source,
                         'An old general-mapping FEX cache stamp remains')
        build=execution.block(source,'bool BuildPs5FexEntryStorage(')
        self.assertIn('storage.mapping_generation = g_runtime.mappings.Generation()',build)
        self.assertIn('storage.executable_mapping_generation = g_runtime.mappings.ExecutableGeneration()',build)
        self.assertLess(build.index('const std::lock_guard lock{g_runtime.mutex}'),
                        build.index('storage.executable_mapping_generation'))
        for start in ('bool TryGuestAccessCache(', 'bool CacheGuestAccessLocked('):
            if start in source:
                self.assertNotIn('ExecutableGeneration',execution.block(source,start))


if __name__=='__main__':unittest.main()
