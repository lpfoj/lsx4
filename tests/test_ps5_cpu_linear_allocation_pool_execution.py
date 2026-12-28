"""Execute allocation-only final-owner handoff; no Presenter/device/build calls."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT/'src/executor/ps5_desktop/gen5_cpu_linear_allocation_pool.h'
CACHE = ROOT/'src/executor/ps5_desktop/gen5_cpu_linear_upload_cache.h'
PREAMBLE = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+HEADER.as_posix()+'"\n#include "'+CACHE.as_posix()+'"\n'+r'''
#include <cassert>
#include <cstdlib>
#include <cstring>
#include <thread>
#include <vector>
using namespace Lsx4::Ps5Desktop;
bool no_alloc{},fail_new{};unsigned allocations{};
void*operator new(size_t n){assert(!no_alloc);++allocations;if(fail_new){fail_new=false;throw std::bad_alloc();}
 if(auto*p=std::malloc(n?n:1))return p;throw std::bad_alloc();}
void operator delete(void*p)noexcept{std::free(p);}void operator delete(void*p,size_t)noexcept{std::free(p);}
struct Resource{unsigned handle{};uint8_t*map{};size_t bytes{};};
std::array<unsigned,1024>destroyed{},destroy_device{},destroy_route{};
void(*on_destroy)(){};
struct Direct{unsigned device=7,route=1;void operator()(Resource&r)noexcept{
 assert(r.handle&&r.map);if(on_destroy)on_destroy();assert(++destroyed[r.handle]==1);
 destroy_device[r.handle]=device;destroy_route[r.handle]=route;delete[]r.map;r={};}};
using Pool=Gen5CpuLinearAllocationPool<Resource,Direct>;
using Key=std::array<uint64_t,16>;
using Cache=Gen5CpuLinearUploadCache<Key,Resource,Pool::CacheDeleter>;
constexpr Pool::DomainKey domain{7,11,1}; // opaque device, generation, actual TRANSFER_SRC-only usage
constexpr Gen5CpuLinearUploadAdmission cpu_ready{true,true,true,true,true};
Pool::Receipt receipt(size_t capacity=16,size_t allocation=4096,Pool::DomainKey owner=domain){
 return {owner,capacity,allocation,true,true,true,true};}
Resource buffer(unsigned handle,size_t bytes=16,uint8_t value=0xD7){Resource r{handle,new uint8_t[bytes],bytes};std::memset(r.map,value,bytes);return r;}
auto source(std::span<const uint8_t> bytes){auto p=std::make_unique<uint8_t[]>(bytes.size());std::memcpy(p.get(),bytes.data(),bytes.size());return p;}
auto seal(Pool&pool,Cache&cache,unsigned handle,const Key&key,std::span<const uint8_t> fresh,size_t allocation=4096){
 auto s=source(fresh);auto r=buffer(handle,fresh.size());
 for(size_t i=0;i<fresh.size();++i)r.map[i]=fresh[i]^0xA7; // a COMPLETE new CPU producer
 auto result=cache.SealCpuInitialized(key,{fresh.size(),0,4},s,fresh.size(),r,fresh.size(),allocation,
  domain.generation,cpu_ready,pool.MakeCacheDeleter(receipt(fresh.size(),allocation),Direct{}));
 assert(result&&!s&&!r.handle);return result;}
'''


class CpuLinearAllocationPool(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_actual_cache_final_owner_only_full_fresh_versions_and_reconvert(self):
        self.execute(PREAMBLE+r'''
int main(){
 no_alloc=true;Pool pool;no_alloc=false;assert(!pool.Snapshot().open);assert(pool.Open(domain,Direct{}));
 Cache cache;Key key{};std::array<uint8_t,16>fresh{};fresh[15]=0x31;
 auto first=seal(pool,cache,1,key,fresh);auto second=cache.FindReady(key,{16,0,4},fresh,11);assert(second);
 cache.ClearLookup();assert(pool.Snapshot().entries==0&&!destroyed[1]);
 first.reset();assert(!pool.Take(domain,16,4096)&&!destroyed[1]);
 // The fixture explicitly represents existing real retirement: ONLY NOW may
 // its final GPU-reader pin leave. No use_count/fence inference in the pool.
 no_alloc=true;second.reset();assert(pool.Snapshot().entries==1&&pool.Snapshot().pooled_bytes==4096);
 auto checkout=pool.Take(domain,16,4096);assert(checkout&&checkout.ResourceValue().handle==1&&!pool.Snapshot().entries);
 assert(checkout.ReceiptValue().buffer_bytes==16&&checkout.ReceiptValue().allocation_bytes==4096);
 auto r=checkout.ReleaseResource();assert(!checkout&&r.handle==1);no_alloc=false;
 fresh[15]^=0x45;auto s=source(fresh);for(size_t i=0;i<16;++i)r.map[i]=fresh[i]^0xA7;
 auto changed=cache.SealCpuInitialized(key,{16,0,4},s,16,r,16,4096,11,cpu_ready,pool.MakeCacheDeleter(receipt(),Direct{}));
 assert(changed&&!s&&!r.handle&&changed->ResourceValue().map[15]==(fresh[15]^0xA7));
 auto wrong=fresh;wrong[15]^=1;assert(!cache.FindReady(key,{16,0,4},wrong,11));
 assert(cache.FindReady(key,{16,0,4},fresh,11)); // source compare remains complete
 pool.CloseAndDrain();cache.ClearLookup();assert(!destroyed[1]);changed.reset();
 assert(destroyed[1]&&!pool.Snapshot().entries&&!cache.LiveBytes());
}
''')

    def test_no_allocation_return_bounds_exact_capacity_and_every_ci_identity(self):
        self.execute(PREAMBLE+r'''
int main(){Pool pool;assert(pool.Open(domain,Direct{}));
 auto put=[&](unsigned id,Pool::Receipt cert){auto r=buffer(id,cert.buffer_bytes?cert.buffer_bytes:16);auto d=pool.MakeCacheDeleter(cert,Direct{23,3});
  no_alloc=true;d(r);assert(!r.handle);no_alloc=false;};
 put(10,receipt(16,4096));assert(pool.Snapshot().entries==1);
 for(auto bad:{Pool::DomainKey{8,11,1},Pool::DomainKey{7,12,1},Pool::DomainKey{7,11,2},Pool::DomainKey{}})
  assert(!pool.Take(bad,16,4096));
 assert(!pool.Take(domain,0,4096)&&!pool.Take(domain,15,4096)&&!pool.Take(domain,17,4096)&&!pool.Take(domain,16,4095));
 assert(pool.Snapshot().entries==1&&pool.Snapshot().pooled_bytes==4096);
 for(unsigned mode=0;mode<10;++mode){auto cert=receipt();
  if(mode==0)cert.exclusive_plain_ci=false;if(mode==1)cert.host_visible_coherent=false;
  if(mode==2)cert.transfer_src_only=false;if(mode==3)cert.mapped_and_bound=false;
  if(mode==4)cert.owner.device=9;if(mode==5)cert.owner.generation=12;if(mode==6)cert.owner.usage=2;
  if(mode==7)cert.buffer_bytes=0;if(mode==8)cert.allocation_bytes=15;if(mode==9)cert.allocation_bytes=SIZE_MAX;
  put(11+mode,cert);assert(destroyed[11+mode]&&destroy_device[11+mode]==23&&destroy_route[11+mode]==3);
  assert(pool.Snapshot().entries==1&&pool.Snapshot().pooled_bytes==4096);}
 // Deleter PFN/device-equivalent values are owned PER allocation, not borrowed
 // from a stack and not replaced by the domain's different direct route.
 {auto c=pool.Take(domain,16,4096);assert(c);assert(!destroyed[10]);}
 assert(destroyed[10]&&destroy_device[10]==23&&destroy_route[10]==3);
 pool.CloseAndDrain();assert(!pool.Snapshot().open);
}
''')

    def test_actual_allocation_bytes_entry_count_and_oom_refusals(self):
        self.execute(PREAMBLE+r'''
int main(){
 static_assert(Pool::MaxEntries==32&&Pool::MaxPooledBytes==32u*1024u*1024u);
 Pool pool;assert(pool.Open(domain,Direct{}));
 for(unsigned i=0;i<32;++i){auto r=buffer(100+i,4);no_alloc=true;pool.MakeCacheDeleter(receipt(4,1u<<20),Direct{})(r);no_alloc=false;assert(!r.handle);}
 assert(pool.Snapshot().entries==32&&pool.Snapshot().pooled_bytes==32u*1024u*1024u);
 auto excess=buffer(132,4);no_alloc=true;pool.MakeCacheDeleter(receipt(4,4),Direct{})(excess);no_alloc=false;
 assert(destroyed[132]&&pool.Snapshot().entries==32);
 auto c=pool.Take(domain,4,1u<<20);assert(c&&pool.Snapshot().entries==31);auto old=c.ReleaseResource();
 auto giant=buffer(133,4);pool.MakeCacheDeleter(receipt(4,(1u<<20)+1),Direct{})(giant);assert(destroyed[133]);
 pool.MakeCacheDeleter(receipt(4,1u<<20),Direct{})(old);assert(pool.Snapshot().entries==32);
 pool.CloseAndDrain();assert(!pool.Snapshot().entries&&!pool.Snapshot().pooled_bytes);
 for(unsigned i=0;i<32;++i)assert(destroyed[100+i]);
 Pool oom;fail_new=true;assert(!oom.Open(domain,Direct{})&&!fail_new&&!oom.Snapshot().open);
 auto r=buffer(140);oom.MakeCacheDeleter(receipt(),Direct{29,7})(r);assert(destroyed[140]&&destroy_device[140]==29);
 assert(oom.Open(domain,Direct{}));oom.CloseAndDrain();
}
''')

    def test_close_before_lookup_clear_late_pins_reopen_and_value_routes(self):
        self.execute(PREAMBLE+r'''
int main(){Pool pool;assert(pool.Open(domain,Direct{}));Cache cache;Key key{};std::array<uint8_t,16>fresh{};
 auto old=seal(pool,cache,200,key,fresh);auto late=pool.MakeCacheDeleter(receipt(),Direct{31,9});
 auto resource=buffer(201);pool.CloseAndDrain();cache.ClearLookup();assert(!destroyed[200]);
 assert(pool.Open({7,12,1},Direct{7,2}));assert(pool.Snapshot().open&&!pool.Snapshot().entries);
 no_alloc=true;old.reset();late(resource);no_alloc=false;
 assert(destroyed[200]&&destroyed[201]&&destroy_device[201]==31&&destroy_route[201]==9);
 assert(pool.Snapshot().entries==0); // old wrappers cannot populate new generation
 assert(!pool.Open({8,12,1},Direct{8,3}));assert(pool.Snapshot().open); // no silent device rebind
 pool.CloseAndDrain();auto fallback=buffer(202);Pool::CacheDeleter{Direct{41,2}}(fallback);
 assert(destroyed[202]&&destroy_device[202]==41);
 // Destroying the pool object closes it, but wrapper carries its real direct
 // route and shared closed state until the last cache owner is gone.
 Cache::Pin survives;
 {Pool scoped;assert(scoped.Open(domain,Direct{}));survives=seal(scoped,cache,203,key,fresh);}
 cache.ClearLookup();assert(!destroyed[203]);survives.reset();assert(destroyed[203]);
}
''')

    def test_checkout_raii_moves_refused_seal_and_domain_move(self):
        self.execute(PREAMBLE+r'''
static_assert(!std::is_copy_constructible_v<Pool::Checkout>);
static_assert(std::is_nothrow_move_constructible_v<Pool::Checkout>);
int main(){Pool a;assert(a.Open(domain,Direct{}));
 for(unsigned id:{300u,301u}){auto r=buffer(id);a.MakeCacheDeleter(receipt(),Direct{})(r);}
 Pool b(std::move(a));assert(!a.Snapshot().open&&b.Snapshot().entries==2);
 auto first=b.Take(domain,16,4096),second=b.Take(domain,16,4096);assert(first&&second);
 auto id=first.ResourceValue().handle;first=std::move(second);assert(destroyed[id]&&!second&&first);
 auto remaining=first.ResourceValue().handle;Pool::Checkout moved(std::move(first));assert(moved&&!first);
 auto rec=moved.ReceiptValue();auto r=moved.ReleaseResource();assert(!moved&&r.handle==remaining);
 Cache refused(1,1);Key key{};std::array<uint8_t,16>fresh{};auto s=source(fresh);auto*before=s.get();
 assert(!refused.SealCpuInitialized(key,{16,0,4},s,16,r,16,4096,11,cpu_ready,b.MakeCacheDeleter(rec,Direct{})));
 assert(s.get()==before&&r.handle==remaining&&!destroyed[remaining]);
 // Refused Seal is still caller-owned: normal unsubmitted/retired cleanup may
 // use the same value wrapper, without reopening a sealed immutable version.
 b.MakeCacheDeleter(rec,Direct{})(r);assert(!r.handle&&b.Snapshot().entries==1);
 Pool replacement;assert(replacement.Open({8,9,1},Direct{8,2}));auto extra=buffer(302);
 replacement.MakeCacheDeleter(receipt(16,4096,{8,9,1}),Direct{8,2})(extra);
 replacement=std::move(b);assert(destroyed[302]&&replacement.Snapshot().entries==1);
 replacement.CloseAndDrain();assert(destroyed[remaining]);
}
''')

    def test_cross_thread_final_pins_fixed_return_no_callback_under_lock(self):
        self.execute(PREAMBLE+r'''
Pool*observed{};void inspect(){assert(!observed->Snapshot().open);}
int main(){Pool pool;observed=&pool;assert(pool.Open(domain,Direct{}));Cache cache;Key key{};std::array<uint8_t,16>fresh{};
 std::array<Cache::Pin,16>pins;
 for(unsigned i=0;i<16;++i){key[0]=i;pins[i]=seal(pool,cache,400+i,key,fresh);}
 cache.ClearLookup();assert(pool.Snapshot().entries==0);
 // These threads model release AFTER the adapter's actual retirement. They
 // are not invented waits or a claim that refcount alone certifies a fence.
 std::array<std::thread,16>threads;
 for(unsigned i=0;i<16;++i)threads[i]=std::thread([pin=std::move(pins[i])]()mutable{pin.reset();});
 for(auto&t:threads)t.join();assert(pool.Snapshot().entries==16&&pool.Snapshot().pooled_bytes==16*4096);
 on_destroy=inspect;pool.CloseAndDrain();on_destroy=nullptr;assert(!pool.Snapshot().entries);
 for(unsigned i=0;i<16;++i)assert(destroyed[400+i]);
}
''')

    def test_ps4_header_contributes_no_tokens(self):
        compiler,env,msvc=support.compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-linear-pool-ps4-') as directory:
            cpp=Path(directory)/'test.cpp';cpp.write_text('#include "'+HEADER.as_posix()+'"\nint preserved;')
            result=subprocess.run(compiler+(['/EP',str(cpp)] if msvc else ['-E','-P',str(cpp)]),cwd=directory,env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            text=re.sub(r'^\s*#pragma once\s*$','',result.stdout,flags=re.M)
            self.assertEqual(re.findall(r'\w+|[^\s]',text),['int','preserved',';'])


if __name__=='__main__':
    unittest.main()
