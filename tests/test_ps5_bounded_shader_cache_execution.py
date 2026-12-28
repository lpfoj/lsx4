"""Production cache: no 257th-shader rejection, bounded retained ownership."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class BoundedShaderCacheExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_eviction_lookup_failure_entries_and_inflight_ownership(self):
        header = (ROOT / 'src/executor/ps5_desktop/bounded_shader_cache.h').as_posix()
        self.execute('#include "' + header + '"\n' + r'''
#include <cassert>
#include <memory>
using Lsx4::Ps5Desktop::BoundedShaderCache;
struct Stage {int id;bool ok;};
int main(){
 BoundedShaderCache<unsigned,std::shared_ptr<Stage>,256> cache;
 auto inflight=std::make_shared<Stage>(Stage{0,true});
 std::weak_ptr<Stage> weak=inflight;
 cache.Insert(0,inflight);
 for(unsigned i=1;i<256;++i)cache.Insert(i,std::make_shared<Stage>(Stage{int(i),i%2==0}));
 assert(cache.Size()==256);
 assert(cache.Find(0)==inflight); // moves hot stage to front
 cache.Insert(256,std::make_shared<Stage>(Stage{256,true}));
 assert(cache.Size()==256&&!cache.Find(1)&&cache.Find(256));
 assert(cache.Find(0)==inflight);
 for(unsigned i=257;i<800;++i){
  cache.Insert(i,std::make_shared<Stage>(Stage{int(i),i%2==0}));
  assert(cache.Size()==256&&cache.Find(i)->id==int(i));
 }
 assert(!cache.Find(0)&&!weak.expired()&&inflight->id==0);
 inflight.reset();assert(weak.expired());
 assert(cache.Find(799)&&!cache.Find(799)->ok); // failed stage is cached too
 auto old=cache.Find(799);
 cache.Insert(799,std::make_shared<Stage>(Stage{799,true}));
 assert(cache.Size()==256&&cache.Find(799)->ok&&!old->ok);
 BoundedShaderCache<int,std::shared_ptr<Stage>,1> single;
 single.Insert(1,old);single.Insert(2,cache.Find(799));
 assert(single.Size()==1&&!single.Find(1)&&single.Find(2));
}
''')
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        self.assertNotIn('graphics_probe_cache.size() >= 256u', source)
        self.assertIn('graphics_probe_cache.Find(cache_key)', source)
        self.assertIn('graphics_probe_cache.Insert(', source)


if __name__ == '__main__':
    unittest.main()
