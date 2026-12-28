"""Execute exact-capacity private snapshot handoff, never guest-memory reuse."""
import hashlib
from pathlib import Path
import re
import subprocess
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / 'src/executor/ps5_desktop/gen5_snapshot_scratch.h'
PREAMBLE = r'''
#define LSX4_PS5_DESKTOP_PATH 1
#include "''' + HEADER.as_posix() + r'''"
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdlib>
#include <new>
using namespace Lsx4::Ps5Desktop;
bool fail_array_new{};
unsigned allocations{}, frees{};
void* operator new[](std::size_t n) {
 if (fail_array_new) {fail_array_new=false;throw std::bad_alloc();}
 if (auto* p=std::malloc(n?n:1)) {++allocations;return p;}
 throw std::bad_alloc();
}
void operator delete[](void* p) noexcept {if(p)++frees;std::free(p);}
void operator delete[](void* p,std::size_t) noexcept {if(p)++frees;std::free(p);}
'''


class SnapshotScratchRelease(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_actual_release_transfers_complete_exact_owner_without_copy(self):
        self.execute(PREAMBLE + r'''
int main() {
 std::unique_ptr<std::uint8_t[]> owned;
 const std::uint8_t* original{};
 {
  Gen5SnapshotScratch pool(8192);
  {
   auto lease=pool.Acquire(4096);unsigned calls{};
   assert(lease.ReadAll([&](void* p,std::size_t n) {
    ++calls;assert(n==4096);auto* b=static_cast<std::uint8_t*>(p);
    for(std::size_t i=0;i<n;++i)b[i]=static_cast<std::uint8_t>(i*17+0x51);
    return true;
   }));
   const auto source=lease.Bytes();original=source.data();
   const auto before_allocations=allocations,before_frees=frees;
   fail_array_new=true;
   static_assert(noexcept(lease.ReleaseExactValid()));
   owned=lease.ReleaseExactValid();
   assert(fail_array_new);fail_array_new=false;
   assert(owned.get()==original&&calls==1&&lease.Bytes().empty());
   assert(allocations==before_allocations&&frees==before_frees);
   assert(!lease.ReleaseExactValid()&&lease.Bytes().empty());
   // The already formed immutable span stays alive via the transferred owner.
   for(std::size_t i=0;i<source.size();++i)
    assert(source[i]==static_cast<std::uint8_t>(i*17+0x51));
  }
  assert(pool.RetainedBytes()==0&&frees==0);
  // A new lease cannot borrow/overwrite the transferred allocation.
  {auto other=pool.Acquire(4096);other.Zero();assert(other.Bytes().data()!=original);}
  assert(pool.RetainedBytes()==4096);
  for(std::size_t i=0;i<4096;++i)assert(owned[i]==static_cast<std::uint8_t>(i*17+0x51));
 }
 assert(frees==1); // Pool destruction released only its different buffer.
 assert(owned.get()==original&&owned[4095]==static_cast<std::uint8_t>(4095*17+0x51));
 owned.reset();assert(frees==allocations&&allocations==2);
 // Existing complete producers also permit the same exact private handoff.
 {Gen5SnapshotScratch pool;
  auto zero=pool.Acquire(33);zero.Zero();auto bytes=zero.ReleaseExactValid();
  assert(bytes&&std::all_of(bytes.get(),bytes.get()+33,[](auto x){return x==0;}));
  auto generated=pool.Acquire(17);
  assert(generated.GenerateAll([](void* p,std::size_t n){std::memset(p,0xb3,n);return true;}));
  auto made=generated.ReleaseExactValid();assert(made&&made[0]==0xb3&&made[16]==0xb3);
 }
 assert(frees==allocations);
}
''')

    def test_actual_refusals_preserve_full_lease_state_and_larger_capacity(self):
        self.execute(PREAMBLE + r'''
int main() {
 Gen5SnapshotScratch pool(8192);
 const std::uint8_t* original{};
 {auto seed=pool.Acquire(4096);seed.Zero();original=seed.Bytes().data();}
 assert(pool.RetainedBytes()==4096);
 {
  auto small=pool.Acquire(2048);assert(small.Bytes().empty());
  assert(!small.ReleaseExactValid()); // Invalid is not a fresh snapshot.
  unsigned calls{};
  assert(small.ReadAll([&](void* p,std::size_t n) {
   ++calls;assert(p==original&&n==2048);std::memset(p,0x37,n);return true;
  }));
  const auto before=small.Bytes();assert(before.data()==original&&before.size()==2048);
  fail_array_new=true;assert(!small.ReleaseExactValid());
  assert(fail_array_new);fail_array_new=false;
  const auto after=small.Bytes();
  assert(after.data()==before.data()&&after.size()==before.size()&&calls==1);
  assert(std::all_of(after.begin(),after.end(),[](auto x){return x==0x37;}));
  assert(pool.RetainedBytes()==0); // Still exclusively owned by this lease.
 }
 assert(pool.RetainedBytes()==4096); // Refusal did not shrink/account as 2048.
 {
  auto empty=pool.Acquire(0);empty.Zero();
  const auto before=empty.Bytes();assert(before.empty());
  assert(!empty.ReleaseExactValid());
  assert(empty.Bytes().data()==before.data()&&empty.Bytes().empty());
 }
 assert(pool.RetainedBytes()==4096); // Empty refusal retains the old allocation.
 {
  auto exact=pool.Acquire(4096);assert(exact.Bytes().empty());
  assert(exact.GenerateAll([&](void* p,std::size_t n) {
   assert(p==original&&n==4096);std::memset(p,0x81,n);return true;
  }));
  auto bytes=exact.ReleaseExactValid();assert(bytes.get()==original&&bytes[4095]==0x81);
 }
 assert(pool.RetainedBytes()==0&&frees==allocations);
 {Gen5SnapshotScratch empty_pool;auto empty=empty_pool.Acquire(0);
  assert(!empty.ReleaseExactValid());empty.Zero();assert(!empty.ReleaseExactValid());}
 assert(frees==allocations);
}
''')

    def test_actual_failed_producers_exceptions_nesting_and_budget(self):
        self.execute(PREAMBLE + r'''
int main() {
 Gen5SnapshotScratch pool(64);
 std::unique_ptr<std::uint8_t[]> transferred;
 {
  auto lease=pool.Acquire(33);const void* original{};unsigned calls{};
  assert(!lease.ReleaseExactValid());
  assert(!lease.ReadAll([&](void* p,std::size_t n) {
   original=p;++calls;assert(n==33);std::memset(p,0x44,7);return false;
  }));
  assert(!lease.ReleaseExactValid()&&lease.Bytes().empty());
  assert(!lease.GenerateAll([&](void* p,std::size_t n) {
   ++calls;assert(p==original&&n==33);std::memset(p,0x62,9);return false;
  }));
  assert(!lease.ReleaseExactValid()&&lease.Bytes().empty());
  try {lease.ReadAll([&](void* p,std::size_t n)->bool {
   ++calls;assert(p==original&&n==33);throw 19;
  });assert(false);}catch(int e){assert(e==19);}
  assert(!lease.ReleaseExactValid()&&lease.Bytes().empty());
  assert(lease.ReadAll([&](void* p,std::size_t n) {
   ++calls;assert(p==original&&n==33);std::memset(p,0x99,n);return true;
  }));
  auto nested=pool.Acquire(17);nested.Zero();
  assert(nested.Bytes().data()!=original&&lease.Bytes()[32]==0x99);
  transferred=lease.ReleaseExactValid();assert(transferred.get()==original&&calls==4);
 }
 assert(pool.RetainedBytes()==17&&transferred[32]==0x99);
 // Release does not impose a new budget or cache-retention policy: ownership
 // of an exact allocation larger than scratch retention is still caller-owned.
 {auto large=pool.Acquire(65);large.Zero();auto bytes=large.ReleaseExactValid();
  assert(bytes&&pool.RetainedBytes()==0&&bytes[64]==0);}
 assert(pool.RetainedBytes()==0&&transferred[32]==0x99);
 transferred.reset();assert(frees==allocations);
 // Original allocation failure semantics and bounded retained state remain.
 fail_array_new=true;
 try {auto failed=pool.Acquire(31);assert(false);}catch(const std::bad_alloc&){}
 assert(!fail_array_new&&pool.RetainedBytes()==0&&frees==allocations);
}
''')

    def test_existing_source_and_all_ps4_header_tokens_unchanged(self):
        text = HEADER.read_text()
        addition = re.search(r'^#if defined\(LSX4_PS5_DESKTOP_PATH\)\n.*?^#endif\n',
                             text, re.M | re.S)
        self.assertIsNotNone(addition)
        original = text[:addition.start()] + text[addition.end():]
        self.assertEqual(hashlib.sha256(original.encode()).hexdigest(),
                         '4927541c12b19723bff68bdc908a48117b4274db2963f6498d69bd57fce0b4ff')
        compiler = Path('C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/29.0.14206865/'
                        'toolchains/llvm/prebuilt/windows-x86_64/bin/clang++.exe')
        if not compiler.is_file():
            self.skipTest('Exact Android NDK clang is required for PS4 token proof')
        result = subprocess.run([str(compiler), '--target=aarch64-linux-android26', '-std=c++23',
            '-E', '-P', '-x', 'c++', '-'], input=re.sub(r'^\s*#include[^\n]*', '', text, flags=re.M),
            capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout+result.stderr)
        tokens = re.findall(r'\w+|[^\s]', result.stdout)
        self.assertEqual(len(tokens), 481)
        self.assertEqual(hashlib.sha256('\0'.join(tokens).encode()).hexdigest(),
                         '90f0679a46ba7020945b89b7436f6b59cb40952d34f955cb6970a69066ba4d42')
        self.assertNotIn('ReleaseExactValid', result.stdout)


if __name__ == '__main__':
    unittest.main()
