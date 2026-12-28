"""Execute exact scratch reuse, complete freshness and no-allocation handoff."""
import hashlib
from pathlib import Path
import re
import subprocess
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT/'src/executor/ps5_desktop/gen5_snapshot_scratch.h'
CACHE = ROOT/'src/executor/ps5_desktop/gen5_cpu_linear_upload_cache.h'
PREAMBLE = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+HEADER.as_posix()+'"\n'+r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cstdlib>
#include <new>
using namespace Lsx4::Ps5Desktop;
bool no_alloc{},fail_array_new{};
unsigned allocations{},frees{},scalar_allocations{};
void* operator new(std::size_t n){assert(!no_alloc);if(auto*p=std::malloc(n?n:1)){++scalar_allocations;return p;}throw std::bad_alloc();}
void operator delete(void*p)noexcept{std::free(p);}void operator delete(void*p,std::size_t)noexcept{std::free(p);}
void* operator new[](std::size_t n){assert(!no_alloc);
 if(fail_array_new){fail_array_new=false;throw std::bad_alloc();}
 if(auto*p=std::malloc(n?n:1)){++allocations;return p;}throw std::bad_alloc();}
void operator delete[](void*p)noexcept{if(p)++frees;std::free(p);}
void operator delete[](void*p,std::size_t)noexcept{if(p)++frees;std::free(p);}
'''


class ExactSnapshotScratch(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_warm_exact_readall_actual_full_cache_find_never_allocates(self):
        self.execute(PREAMBLE+'\n#include "'+CACHE.as_posix()+'"\n'+r'''
using Key=std::array<uint64_t,16>;struct Resource{unsigned handle{};};
unsigned destroyed{};struct Deleter{void operator()(Resource&r)noexcept{assert(r.handle==7);++destroyed;r={};}};
using Cache=Gen5CpuLinearUploadCache<Key,Resource,Deleter>;
int main(){
 Cache cache;Key key{};Gen5CpuLinearUploadLayout layout{128,0,4};
 std::array<uint8_t,128> canonical{};for(size_t i=0;i<canonical.size();++i)canonical[i]=uint8_t(i*19);
 auto owned=std::make_unique<uint8_t[]>(128);std::memcpy(owned.get(),canonical.data(),128);Resource resource{7};
 auto born=cache.SealCpuInitialized(key,layout,owned,128,resource,128,128,11,{true,true,true,true,true},Deleter{});
 assert(born);born.reset();Gen5SnapshotScratch pool(32u*1024u*1024u);const uint8_t*pointer{};
 {auto warm=pool.AcquireExact(128);assert(warm.ReadAll([&](void*p,size_t n){std::memcpy(p,canonical.data(),n);return true;}));pointer=warm.Bytes().data();}
 assert(pool.RetainedBytes()==128);const auto before=allocations,scalar_before=scalar_allocations,free_before=frees;
 no_alloc=true;fail_array_new=true;
 for(unsigned use=0;use<128;++use){
  auto snapshot=pool.AcquireExact(128);assert(snapshot.Bytes().empty());unsigned full_reads{};
  assert(snapshot.ReadAll([&](void*p,size_t n){++full_reads;assert(p==pointer&&n==128);std::memcpy(p,canonical.data(),n);return true;}));
  auto ready=cache.FindReady(key,layout,snapshot.Bytes(),11);assert(ready&&full_reads==1);
 }
 assert(fail_array_new&&allocations==before&&scalar_allocations==scalar_before&&frees==free_before);
 // Equal allocation is reused, NEVER equal contents: read and compare the
 // complete current source each time, including a changed final byte.
 canonical.back()^=1;{auto snapshot=pool.AcquireExact(128);
  assert(snapshot.ReadAll([&](void*p,size_t n){std::memcpy(p,canonical.data(),n);return true;}));
  assert(snapshot.Bytes().data()==pointer&&!cache.FindReady(key,layout,snapshot.Bytes(),11));}
 no_alloc=false;fail_array_new=false;assert(cache.stats.hits==128&&cache.stats.changed==1);
 cache.ClearLookup();assert(destroyed==1&&pool.RetainedBytes()==128);
}
''')

    def test_exact_full_source_promotion_same_owner_noalloc_and_refused_seal(self):
        self.execute(PREAMBLE+'\n#include "'+CACHE.as_posix()+'"\n'+r'''
struct Resource{unsigned handle{};};struct Deleter{void operator()(Resource&r)noexcept{r={};}};
using Cache=Gen5CpuLinearUploadCache<std::array<uint64_t,16>,Resource,Deleter>;
int main(){
 Gen5SnapshotScratch pool(32u*1024u*1024u);std::unique_ptr<uint8_t[]>owned;const uint8_t*pointer{};
 {auto snapshot=pool.AcquireExact(4096);unsigned reads{};
  assert(snapshot.ReadAll([&](void*p,size_t n){++reads;assert(n==4096);std::memset(p,0x83,n);return true;}));
  auto same_fresh=snapshot.Bytes();pointer=same_fresh.data();const auto before=allocations,free_before=frees;
  no_alloc=true;fail_array_new=true;owned=snapshot.ReleaseExactValid();
  assert(fail_array_new&&owned.get()==pointer&&snapshot.Bytes().empty()&&reads==1);
  assert(allocations==before&&frees==free_before&&same_fresh[0]==0x83&&same_fresh[4095]==0x83);
  assert(!snapshot.ReleaseExactValid());no_alloc=false;fail_array_new=false;
 }
 assert(!pool.RetainedBytes());
 // An optional cache refusal must leave the SAME fresh snapshot owned for
 // the old later fallback; there is no second source read or dangling loan.
 Cache refused(0,0);Resource resource{9};const std::array<uint64_t,16>key{};
 no_alloc=true;auto pin=refused.SealCpuInitialized(key,{4096,0,4},owned,4096,resource,4096,4096,1,
  {true,true,true,true,true},Deleter{});assert(!pin&&owned.get()==pointer&&resource.handle==9);no_alloc=false;
 std::array<uint8_t,4096>fallback{};std::memcpy(fallback.data(),owned.get(),fallback.size());
 assert(fallback.front()==0x83&&fallback.back()==0x83);
 {auto next=pool.AcquireExact(4096);next.Zero();assert(next.Bytes().data()!=pointer&&owned[4095]==0x83);}
 owned.reset();assert(pool.RetainedBytes()==4096&&frees+1==allocations);
}
''')

    def test_mixed_sizes_exact_capacity_drop_before_allocation_and_oom_recovery(self):
        self.execute(PREAMBLE+r'''
int main(){
 Gen5SnapshotScratch pool(8192);const uint8_t*old{};
 {auto seed=pool.AcquireExact(4096);seed.Zero();old=seed.Bytes().data();}
 assert(pool.RetainedBytes()==4096);auto before=allocations,free_before=frees;
 fail_array_new=true;
 try{auto failed=pool.AcquireExact(2048);assert(false);}catch(const std::bad_alloc&){}
 // Even a smaller replacement discards the previous larger pool BEFORE new.
 assert(!fail_array_new&&!pool.RetainedBytes()&&allocations==before&&frees==free_before+1);
 {auto recover=pool.AcquireExact(2048);recover.Zero();auto s=recover.ReleaseExactValid();
  assert(s&&s[2047]==0);assert(!pool.RetainedBytes());}
 assert(frees==allocations);
 {auto seed=pool.AcquireExact(17);seed.Zero();}
 for(size_t size:{size_t(33),size_t(8),size_t(8192),size_t(1)}){
  before=allocations;free_before=frees;
  {auto exact=pool.AcquireExact(size);assert(allocations==before+1&&frees==free_before+1);
   exact.Zero();no_alloc=true;auto owner=exact.ReleaseExactValid();no_alloc=false;
   assert(owner&&owner[size-1]==0);}
  assert(!pool.RetainedBytes());
  {auto next=pool.AcquireExact(23);next.Zero();}
 }
 // Same-sized checkout is the no-copy/no-new fast path even when a new[]
 // failure is pending. The pointer and allocation count are unchanged.
 const uint8_t*warm{};{auto seed=pool.AcquireExact(23);seed.Zero();warm=seed.Bytes().data();}
 before=allocations;free_before=frees;fail_array_new=true;no_alloc=true;
 {auto same=pool.AcquireExact(23);same.Zero();assert(same.Bytes().data()==warm);}
 no_alloc=false;assert(fail_array_new&&allocations==before&&frees==free_before);fail_array_new=false;
}
''')

    def test_partial_reads_exceptions_nested_leases_empty_and_retention_budget(self):
        self.execute(PREAMBLE+r'''
int main(){
 Gen5SnapshotScratch pool(64);const uint8_t*outer_ptr{};
 {auto outer=pool.AcquireExact(33);assert(!outer.ReleaseExactValid()&&outer.Bytes().empty());
  assert(!outer.ReadAll([](void*p,size_t){std::memset(p,0x44,7);return false;}));
  assert(outer.Bytes().empty()&&!outer.ReleaseExactValid());
  assert(!outer.GenerateAll([](void*p,size_t){std::memset(p,0x51,9);return false;}));
  assert(outer.Bytes().empty()&&!outer.ReleaseExactValid());
  try{outer.ReadAll([](void*,size_t)->bool{throw 19;});assert(false);}catch(int e){assert(e==19);}
  assert(outer.Bytes().empty()&&!outer.ReleaseExactValid());
  assert(outer.ReadAll([&](void*p,size_t n){outer_ptr=static_cast<uint8_t*>(p);std::memset(p,0xa7,n);return true;}));
  {auto nested=pool.AcquireExact(17);nested.Zero();assert(nested.Bytes().data()!=outer_ptr);}
  assert(pool.RetainedBytes()==17&&outer.Bytes()[32]==0xa7);
  // New mismatched exact checkout cannot steal/overwrite the active outer.
  {auto nested=pool.AcquireExact(18);nested.Zero();assert(nested.Bytes().data()!=outer_ptr);}
  assert(pool.RetainedBytes()==18&&outer.Bytes()[32]==0xa7);
 }
 assert(pool.RetainedBytes()==33);
 {auto large=pool.AcquireExact(65);large.Zero();assert(!pool.RetainedBytes());}
 assert(!pool.RetainedBytes()); // budget controls retention, not active size.
 {auto exact=pool.AcquireExact(65);exact.Zero();auto owned=exact.ReleaseExactValid();assert(owned&&owned[64]==0);}
 assert(!pool.RetainedBytes());
 {auto zero=pool.AcquireExact(0);assert(zero.Bytes().empty());zero.Zero();assert(!zero.ReleaseExactValid());}
 assert(!pool.RetainedBytes()&&frees==allocations);
}
''')

    def test_old_acquire_capacity_behavior_and_source_body_unchanged(self):
        self.execute(PREAMBLE+r'''
int main(){
 Gen5SnapshotScratch pool(8192);const uint8_t*larger{};
 {auto seed=pool.Acquire(4096);seed.Zero();larger=seed.Bytes().data();}
 const auto before=allocations;no_alloc=true;
 {auto old=pool.Acquire(2048);old.Zero();assert(old.Bytes().data()==larger&&!old.ReleaseExactValid());}
 no_alloc=false;assert(allocations==before&&pool.RetainedBytes()==4096);
 {auto exact=pool.AcquireExact(2048);exact.Zero();auto owned=exact.ReleaseExactValid();assert(owned);}
 assert(!pool.RetainedBytes());
 // Original Acquire continues retaining larger capacity on a zero-size lease.
 {auto seed=pool.Acquire(17);seed.Zero();}
 {auto zero=pool.Acquire(0);zero.Zero();assert(zero.Bytes().empty());}
 assert(pool.RetainedBytes()==17);
}
''')
        text = HEADER.read_text()
        addition = re.search(r'^#if defined\(LSX4_PS5_DESKTOP_PATH\)\n'
                             r'    // Reuse ONLY equal-capacity storage\..*?^#endif\n',text,re.M|re.S)
        self.assertIsNotNone(addition)
        previous = text[:addition.start()]+text[addition.end():]
        self.assertEqual(hashlib.sha256(previous.encode()).hexdigest(),
                         '6830201c1cef89806801b202538d8cc316dc82246dda18c649f3d818768d9a33')
        self.assertEqual(support.block(text,'    Lease Acquire(std::size_t size)'),
                         '    Lease Acquire(std::size_t size) { return Lease{*this, size}; }')

    def test_entire_ps4_header_preprocessed_tokens_exactly_unchanged(self):
        text = HEADER.read_text()
        compiler = Path('C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/29.0.14206865/'
                        'toolchains/llvm/prebuilt/windows-x86_64/bin/clang++.exe')
        if not compiler.is_file():
            self.skipTest('Exact Android NDK clang is required for PS4 token proof')
        result = subprocess.run([str(compiler),'--target=aarch64-linux-android26','-std=c++23',
            '-E','-P','-x','c++','-'],input=re.sub(r'^\s*#include[^\n]*','',text,flags=re.M),
            capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
        tokens = re.findall(r'\w+|[^\s]',result.stdout)
        self.assertEqual(len(tokens),481)
        self.assertEqual(hashlib.sha256('\0'.join(tokens).encode()).hexdigest(),
                         '90f0679a46ba7020945b89b7436f6b59cb40952d34f955cb6970a69066ba4d42')
        self.assertNotIn('AcquireExact',result.stdout)
        self.assertNotIn('ReleaseExactValid',result.stdout)


if __name__ == '__main__':
    unittest.main()
