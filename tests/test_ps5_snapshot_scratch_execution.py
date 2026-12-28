"""Real C++ scratch lease: full freshness, failed reads, zero, nesting and budget."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]

class SnapshotScratch(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_lease_freshness_failure_nesting_zero_and_budget(self):
        header=(ROOT/'src/executor/ps5_desktop/gen5_snapshot_scratch.h').as_posix()
        self.execute('#include "'+header+'"\n#include <cassert>\n#include <algorithm>\n'+r'''
using namespace Lsx4::Ps5Desktop;
int main() {
 Gen5SnapshotScratch pool(8192);
 const uint8_t* first{};
 {
  auto a=pool.Acquire(4096);assert(a.Bytes().empty());
  assert(a.ReadAll([](void* p,size_t n){std::memset(p,0x79,n);return true;}));
  first=a.Bytes().data();assert(a.Bytes().back()==0x79);
  auto b=pool.Acquire(2048);b.Zero();assert(b.Bytes().data()!=a.Bytes().data());
  assert(a.Bytes().back()==0x79 && b.Bytes().back()==0);
 }
 assert(pool.RetainedBytes()==4096);
 {
  auto a=pool.Acquire(4096);assert(a.Bytes().empty());unsigned reads=0;
  assert(a.ReadAll([&](void* p,size_t n){++reads;std::memset(p,0x38,n);return true;}));
  assert(a.Bytes().data()==first && a.Bytes().back()==0x38 && reads==1);
  // A partial failed read may mutate private scratch, never publish old tail.
  assert(!a.ReadAll([](void* p,size_t){std::memset(p,0xa7,17);return false;}));
  assert(a.Bytes().empty());
  assert(!a.GenerateAll([](void* p,size_t){std::memset(p,0xb7,13);return false;}));
  assert(a.Bytes().empty());
  assert(a.GenerateAll([](void* p,size_t n){std::memset(p,0x51,n);return true;}));
  assert(a.Bytes().back()==0x51);
  a.Zero();assert(std::all_of(a.Bytes().begin(),a.Bytes().end(),[](auto x){return x==0;}));
 }
 {auto big=pool.Acquire(8193);big.Zero();assert(pool.RetainedBytes()==0);}
 assert(pool.RetainedBytes()==0);
 {auto small=pool.Acquire(17);small.Zero();assert(small.Bytes().size()==17);}
 assert(pool.RetainedBytes()==17);
 {auto empty=pool.Acquire(0);empty.Zero();assert(empty.Bytes().empty());}
 assert(pool.RetainedBytes()==17);
 // Exception paths return ownership without publishing a partial snapshot.
 try {auto a=pool.Acquire(128);a.ReadAll([](void*,size_t)->bool{throw 7;});}
 catch(int e){assert(e==7);}
 assert(pool.RetainedBytes()==128);
}
''')

    def test_presenter_retains_full_read_and_scoped_lifetime(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        self.assertEqual(source.count('presenter.gen5_snapshot_scratch.Acquire(native.guest_size)'),1)
        self.assertIn('presenter.gen5_snapshot_scratch.Acquire(depth_alias ? 0u : native.guest_size)',source)
        self.assertEqual(source.count('snapshot.ReadAll([&](void* data, std::size_t size)'),2)
        self.assertIn('if (null_image) snapshot.Zero();',source)
        self.assertIn('tiled=depth_guest_snapshots[plane];depth_alias=true;',source)
        self.assertNotIn('gen5_snapshot_scratch',(ROOT/'src/executor/native_runtime_api.cpp').read_text())
