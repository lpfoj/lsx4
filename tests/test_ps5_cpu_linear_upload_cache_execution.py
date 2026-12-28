"""Execute CPU-ready immutable upload ownership; no Vulkan/device/renderer wiring."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT/'src/executor/ps5_desktop/gen5_cpu_linear_upload_cache.h'
SCRATCH = ROOT/'src/executor/ps5_desktop/gen5_snapshot_scratch.h'
PREAMBLE = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+HEADER.as_posix()+'"\n'+r'''
#include <cassert>
#include <cstdlib>
#include <vector>
#include <thread>
using namespace Lsx4::Ps5Desktop;
unsigned allocation_countdown{}; bool no_alloc{};
void* operator new(size_t size){assert(!no_alloc);if(allocation_countdown&&!--allocation_countdown)throw std::bad_alloc();
 if(auto*p=std::malloc(size?size:1))return p;throw std::bad_alloc();}
void operator delete(void*p)noexcept{std::free(p);} void operator delete(void*p,size_t)noexcept{std::free(p);}
using Key=std::array<uint64_t,16>;
struct Resource{unsigned handle{};uint8_t*map{};size_t size{};};
std::array<unsigned,2048> destroyed{},device_destroyed{};
void(*during_destroy)(){};
struct Deleter{unsigned device=7;void operator()(Resource&r)noexcept{
 assert(r.handle&&r.handle<destroyed.size()&&r.map);if(during_destroy)during_destroy();
 assert(++destroyed[r.handle]==1);device_destroyed[r.handle]=device;delete[]r.map;r={};}};
using Cache=Gen5CpuLinearUploadCache<Key,Resource,Deleter>;
constexpr Gen5CpuLinearUploadAdmission ready{true,true,true,true,true};
using Layout=Gen5CpuLinearUploadLayout;
auto capture(std::span<const uint8_t> bytes){auto p=std::make_unique<uint8_t[]>(bytes.size());
 std::memcpy(p.get(),bytes.data(),bytes.size());return p;}
Resource buffer(unsigned handle,size_t bytes,uint8_t value=0xa7){Resource r{handle,new uint8_t[bytes],bytes};
 std::memset(r.map,value,bytes);return r;}
auto seal(Cache&cache,unsigned handle,const Key&key,std::span<const uint8_t>sourceBytes,
          Layout layout={16,0,4},size_t allocation=4096,uint64_t generation=11){
 auto source=capture(sourceBytes);const auto bytes=layout.buffer_offset+layout.linear_bytes;
 auto resource=buffer(handle,bytes);auto pin=cache.SealCpuInitialized(key,layout,source,sourceBytes.size(),
  resource,bytes,allocation,generation,ready,Deleter{});
 assert(pin&&!source&&!resource.handle&&!resource.map);return pin;}
'''


class CpuLinearUploadCache(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_cpu_ready_immediately_two_readonly_transfers_and_full_identity(self):
        self.execute(PREAMBLE+r'''
static_assert(std::is_same_v<Cache::Pin,std::shared_ptr<const Cache::Owner>>);
static_assert(std::is_same_v<decltype(std::declval<const Cache::Owner&>().ResourceValue()),const Resource&>);
int main(){
 no_alloc=true;Cache cache;no_alloc=false;Key key{};Layout layout{128,16,16};
 std::vector<uint8_t> fresh(256);for(size_t i=0;i<fresh.size();++i)fresh[i]=uint8_t(i*19);
 auto born=seal(cache,1,key,fresh,layout);assert(born->Generation()==11&&born->SourceBytes()==256);
 assert(born->BufferBytes()==144&&born->AllocationBytes()==4096&&born->LinearBytes()==128&&born->BufferOffset()==16);
 assert(born->LayoutValue()==layout&&born->KeyValue()==key);born.reset();
 // No GPU submission or fence exists here. The complete CPU-written private
 // TRANSFER_SRC payload is already immutable; both transfers only READ it.
 no_alloc=true;auto transfer1=cache.FindReady(key,layout,fresh,11);
 auto transfer2=cache.FindReady(key,layout,fresh,11);
 assert(transfer1&&transfer2&&transfer1.get()==transfer2.get());
 assert(cache.stats.hits==2&&cache.stats.busy_shared_hits==1);
 std::array<uint8_t,128> image1{},image2{};
 std::memcpy(image1.data(),transfer1->ResourceValue().map+16,128);
 std::memcpy(image2.data(),transfer2->ResourceValue().map+16,128);assert(image1==image2&&image1[127]==0xa7);
 for(size_t i=0;i<key.size();++i){auto other=key;other[i]=1;assert(!cache.FindReady(other,layout,fresh,11));}
 for(size_t i=0;i<fresh.size();++i){fresh[i]^=1;assert(!cache.FindReady(key,layout,fresh,11));fresh[i]^=1;}
 assert(!cache.FindReady(key,layout,std::span(fresh).first(255),11));
 assert(!cache.FindReady(key,layout,{},11)&&!cache.FindReady(key,layout,fresh,0));
 assert(!cache.FindReady(key,layout,fresh,12));
 for(auto other:{Layout{112,16,16},Layout{128,32,16},Layout{128,16,8}})
  assert(!cache.FindReady(key,other,fresh,11));
 cache.ClearLookup();assert(cache.CachedEntries()==0&&cache.LiveOwners()==1&&cache.LiveBytes()==4352);
 transfer1.reset();assert(!destroyed[1]);
 // A pending consumer pin survives lookup eviction. No early pool return.
 std::memcpy(image2.data(),transfer2->ResourceValue().map+16,128);assert(image2==image1);
 transfer2.reset();assert(destroyed[1]==1&&!cache.LiveOwners()&&!cache.LiveBytes());no_alloc=false;
}
''')

    def test_live_owner_actual_allocation_entry_caps_and_idle_lru(self):
        self.execute(PREAMBLE+r'''
int main(){
 static_assert(Cache::MaxLiveOwners==64&&Cache::MaxLiveBytes==128u*1024u*1024u);
 static_assert(Cache::MaxEntryBytes==32u*1024u*1024u&&Cache::MaxSourceBytes==32u*1024u*1024u);
 Key key{};std::array<uint8_t,1> fresh{0x39};Layout layout{1,0,1};Cache cache;
 std::array<Cache::Pin,64> consumers;constexpr size_t each=2u*1024u*1024u;
 // Mock driver allocation metadata is deliberately larger than the mapped
 // range: credits must charge ACTUAL allocation bytes, never linear bytes.
 for(unsigned i=0;i<64;++i){key[0]=i;consumers[i]=seal(cache,10+i,key,fresh,layout,each-1);}
 assert(cache.LiveOwners()==64&&cache.LiveBytes()==128u*1024u*1024u&&cache.CachedEntries()==64);
 key[0]=64;auto source=capture(fresh);auto*before=source.get();auto resource=buffer(74,1);
 auto refuse=[&]{assert(!cache.SealCpuInitialized(key,layout,source,1,resource,1,each-1,11,ready,Deleter{}));
  assert(source.get()==before&&resource.handle==74&&!destroyed[74]);};
 refuse();cache.TrimIdleLookup(0);assert(cache.CachedEntries()==64);cache.ClearLookup();
 assert(!cache.CachedEntries()&&cache.LiveOwners()==64&&cache.LiveBytes()==64*each);refuse();
 consumers[0].reset();assert(cache.LiveOwners()==63&&cache.LiveBytes()==63*each);
 auto newest=cache.SealCpuInitialized(key,layout,source,1,resource,1,each-1,11,ready,Deleter{});assert(newest);
 cache.ClearLookup();newest.reset();for(auto&pin:consumers)pin.reset();assert(!cache.LiveOwners()&&!cache.LiveBytes());
 // An entry exactly at the cap is admitted; +1 refuses without replacing it.
 key={};auto cap=seal(cache,80,key,fresh,layout,Cache::MaxEntryBytes-1);cap.reset();
 source=capture(fresh);before=source.get();resource=buffer(81,1);
 assert(!cache.SealCpuInitialized(key,layout,source,1,resource,1,Cache::MaxEntryBytes,11,ready,Deleter{}));
 assert(source.get()==before&&resource.handle==81&&cache.CachedEntries()==1&&cache.LiveBytes()==Cache::MaxEntryBytes);
 Deleter{}(resource);cache.ClearLookup();
 Cache small(48,3);key={};auto a=seal(small,90,key,fresh,layout,15);key[0]=1;auto b=seal(small,91,key,fresh,layout,15);
 key[0]=2;auto c=seal(small,92,key,fresh,layout,15);a.reset();b.reset();c.reset();key[0]=0;
 {auto hot=small.FindReady(key,layout,fresh,11);assert(hot);}
 small.TrimIdleLookup(2);assert(destroyed[91]&&!destroyed[90]&&!destroyed[92]&&small.LiveBytes()==32);
 small.ClearLookup();assert(!small.LiveOwners()&&!small.LiveBytes());
}
''')

    def test_layout_certificates_sizes_overflow_and_zero_limits_strong_refusal(self):
        self.execute(PREAMBLE+r'''
int main(){
 Key key{};std::array<uint8_t,128> fresh{};Layout layout{128,16,16};Cache cache;
 auto old=seal(cache,100,key,fresh,layout);old.reset();
 auto source=capture(fresh);auto*before=source.get();auto resource=buffer(101,144);
 auto check=[&]{assert(source.get()==before&&resource.handle==101&&resource.map&&cache.CachedEntries()==1&&cache.LiveOwners()==1);};
 for(auto cert:{Gen5CpuLinearUploadAdmission{false,true,true,true,true},
  Gen5CpuLinearUploadAdmission{true,false,true,true,true},Gen5CpuLinearUploadAdmission{true,true,false,true,true},
  Gen5CpuLinearUploadAdmission{true,true,true,false,true},Gen5CpuLinearUploadAdmission{true,true,true,true,false}}){
  assert(!cache.SealCpuInitialized(key,layout,source,128,resource,144,4096,11,cert,Deleter{}));check();}
 const auto huge=std::numeric_limits<size_t>::max();
 for(auto invalid:{Layout{0,0,4},Layout{128,0,0},Layout{128,0,3},Layout{127,0,16},
  Layout{128,1,1},Layout{128,4,8},Layout{128,8,16},Layout{16,huge-15,16},Layout{128,32,16}}){
  assert(!cache.SealCpuInitialized(key,invalid,source,128,resource,144,4096,11,ready,Deleter{}));check();}
 for(auto n:{size_t(0),Cache::MaxSourceBytes+1,huge}){
  assert(!cache.SealCpuInitialized(key,layout,source,n,resource,144,4096,11,ready,Deleter{}));check();}
 for(auto n:{size_t(0),size_t(143),Cache::MaxEntryBytes,huge}){
  assert(!cache.SealCpuInitialized(key,layout,source,128,resource,144,n,11,ready,Deleter{}));check();}
 assert(!cache.SealCpuInitialized(key,layout,source,128,resource,144,4096,0,ready,Deleter{}));check();
 std::unique_ptr<uint8_t[]> absent;
 assert(!cache.SealCpuInitialized(key,layout,absent,128,resource,144,4096,11,ready,Deleter{}));check();
 Cache zero_bytes(0,64),zero_owners(8192,0);
 for(auto*empty:{&zero_bytes,&zero_owners}){
  assert(!empty->SealCpuInitialized(key,layout,source,128,resource,144,4096,11,ready,Deleter{}));
  assert(source.get()==before&&resource.handle==101&&!empty->LiveBytes()&&!empty->CachedEntries());}
 for(auto invalid:{Layout{0,0,4},Layout{128,1,4},Layout{127,0,16}})
  assert(!cache.FindReady(key,invalid,fresh,11));
 auto cached=cache.FindReady(key,layout,fresh,11);assert(cached&&cached->ResourceValue().handle==100);
 Deleter{}(resource);cache.ClearLookup();cached.reset();
}
''')

    def test_oom_key_exceptions_and_refused_replacement_never_move_or_evict(self):
        self.execute(PREAMBLE+r'''
struct ThrowKey{unsigned value{};static inline bool fail_copy{},fail_equal{};
 ThrowKey()=default;ThrowKey(const ThrowKey&o):value(o.value){if(fail_copy)throw std::bad_alloc();}
 bool operator==(const ThrowKey&o)const{if(fail_equal)throw std::bad_alloc();return value==o.value;}};
using ThrowCache=Gen5CpuLinearUploadCache<ThrowKey,Resource,Deleter>;
int main(){
 Key key{};Layout layout{16,0,4};std::array<uint8_t,16> fresh{};
 for(unsigned failure=1;failure<=2;++failure){Cache cache;auto source=capture(fresh);auto*before=source.get();auto resource=buffer(200+failure,16);
  allocation_countdown=failure;assert(!cache.SealCpuInitialized(key,layout,source,16,resource,16,1024,11,ready,Deleter{}));
  allocation_countdown=0;assert(source.get()==before&&resource.handle==200+failure&&!cache.CachedEntries()&&!cache.LiveBytes()&&!cache.LiveOwners());
  Deleter{}(resource);}
 Cache cache;auto old=seal(cache,210,key,fresh);old.reset();auto source=capture(fresh);auto*before=source.get();auto resource=buffer(211,16);
 allocation_countdown=1;assert(!cache.SealCpuInitialized(key,layout,source,16,resource,16,4096,11,ready,Deleter{}));allocation_countdown=0;
 assert(source.get()==before&&resource.handle==211&&cache.CachedEntries()==1&&cache.LiveOwners()==1&&!destroyed[210]);
 {auto pin=cache.FindReady(key,layout,fresh,11);assert(pin&&pin->ResourceValue().handle==210);}
 ThrowKey k;ThrowCache throwing;ThrowKey::fail_copy=true;
 assert(!throwing.SealCpuInitialized(k,layout,source,16,resource,16,4096,11,ready,Deleter{}));ThrowKey::fail_copy=false;
 assert(source.get()==before&&resource.handle==211&&!throwing.CachedEntries());
 auto pin=throwing.SealCpuInitialized(k,layout,source,16,resource,16,4096,11,ready,Deleter{23});assert(pin);
 source=capture(fresh);before=source.get();resource=buffer(212,16);ThrowKey::fail_equal=true;
 assert(!throwing.SealCpuInitialized(k,layout,source,16,resource,16,4096,11,ready,Deleter{}));assert(!throwing.FindReady(k,layout,fresh,11));
 ThrowKey::fail_equal=false;assert(source.get()==before&&resource.handle==212&&throwing.CachedEntries()==1&&throwing.LiveOwners()==1);
 Deleter{}(resource);throwing.ClearLookup();pin.reset();assert(destroyed[211]&&device_destroyed[211]==23);
 cache.ClearLookup();
}
''')

    def test_versioning_by_value_deleter_reset_domains_and_cross_thread_last_pin(self):
        self.execute(PREAMBLE+r'''
Cache*observed{};size_t expected_bytes{},expected_owners{};
void inspect_before_credit_release(){assert(observed->LiveBytes()==expected_bytes&&observed->LiveOwners()==expected_owners);}
int main(){
 Key key{};Layout layout{16,0,4};std::array<uint8_t,16> fresh{};Cache::Pin old_version,new_version;
 {Cache cache;auto source=capture(fresh);auto resource=buffer(300,16,0x11);Deleter route{31};
  old_version=cache.SealCpuInitialized(key,layout,source,16,resource,16,1024,11,ready,route);route.device=99;
  fresh[15]=7;assert(!cache.FindReady(key,layout,fresh,11));source=capture(fresh);resource=buffer(301,16,0x22);
  new_version=cache.SealCpuInitialized(key,layout,source,16,resource,16,1024,11,ready,Deleter{32});
  assert(new_version&&cache.LiveOwners()==2&&cache.CachedEntries()==1&&old_version->Source()[15]==0&&new_version->Source()[15]==7);
  assert(old_version->ResourceValue().map[15]==0x11&&new_version->ResourceValue().map[15]==0x22);
  cache.ClearLookup();assert(cache.LiveOwners()==2);}
 assert(!destroyed[300]&&!destroyed[301]);old_version.reset();new_version.reset();
 assert(destroyed[300]&&destroyed[301]&&device_destroyed[300]==31&&device_destroyed[301]==32);
 Cache original(128,1);auto pin=seal(original,310,key,fresh,layout,16);Cache moved(std::move(original));
 assert(!original.CachedEntries()&&moved.CachedEntries()==1&&moved.LiveOwners()==1);
 moved=Cache{};assert(!moved.CachedEntries()&&moved.LiveOwners()==1&&moved.LiveBytes()==32);
 auto source=capture(fresh);auto*before=source.get();auto resource=buffer(311,16);
 assert(!moved.SealCpuInitialized(key,layout,source,16,resource,16,16,11,ready,Deleter{}));
 assert(source.get()==before&&resource.handle==311);
 Cache incoming;key[0]=2;auto other=seal(incoming,312,key,fresh,layout,16);
 moved=std::move(incoming);assert(incoming.CachedEntries()==1&&incoming.LiveOwners()==1&&moved.LiveOwners()==1&&moved.stats.refusals==1);
 // Last pin release may run on a different thread. Credits remain live until
 // the actual resource destroy callback and source free have completed.
 observed=&moved;expected_bytes=32;expected_owners=1;during_destroy=inspect_before_credit_release;
 std::thread release([held=std::move(pin)]()mutable{held.reset();});release.join();during_destroy=nullptr;
 assert(destroyed[310]&&!moved.LiveOwners()&&!moved.LiveBytes());
 auto replacement=moved.SealCpuInitialized(key,layout,source,16,resource,16,16,11,ready,Deleter{});assert(replacement);
 moved.ClearLookup();replacement.reset();incoming.ClearLookup();other.reset();assert(destroyed[311]&&destroyed[312]);
}
''')

    def test_actual_full_snapshot_read_and_complete_cpu_producer_required(self):
        self.execute(PREAMBLE+'\n#include "'+SCRATCH.as_posix()+'"\n'+r'''
int main(){
 Key key{};Layout layout{16,0,4};std::array<uint8_t,16> canonical{};Cache cache;
 auto old=seal(cache,400,key,canonical,layout,16);old.reset();Gen5SnapshotScratch scratch;
 auto snapshot=scratch.Acquire(16);size_t full_reads{};
 auto read=[&](uint8_t*out,size_t bytes){++full_reads;assert(bytes==canonical.size());std::memcpy(out,canonical.data(),bytes);return true;};
 assert(snapshot.ReadAll(read));auto first=cache.FindReady(key,layout,snapshot.Bytes(),11);assert(first&&full_reads==1);
 canonical[15]=1;assert(snapshot.ReadAll(read));assert(!cache.FindReady(key,layout,snapshot.Bytes(),11)&&full_reads==2);
 auto owned=snapshot.ReleaseExactValid();assert(owned&&snapshot.Bytes().empty());auto resource=buffer(401,16,0x44);
 auto incomplete=ready;incomplete.full_cpu_linear_initialized=false;auto*before=owned.get();
 assert(!cache.SealCpuInitialized(key,layout,owned,16,resource,16,16,11,incomplete,Deleter{}));
 assert(owned.get()==before&&resource.handle==401&&cache.CachedEntries()==1);
 auto updated=cache.SealCpuInitialized(key,layout,owned,16,resource,16,16,11,ready,Deleter{});assert(updated);
 auto failed=scratch.Acquire(16);assert(!failed.ReadAll([](uint8_t*out,size_t){out[0]=0x99;return false;}));
 assert(failed.Bytes().empty()&&!cache.FindReady(key,layout,failed.Bytes(),11));
 // Failed/partial source reads expose no bytes and cannot authorize old L.
 assert(cache.stats.hits==1&&first->Source()[15]==0&&updated->Source()[15]==1);
 cache.ClearLookup();first.reset();updated.reset();assert(destroyed[400]&&destroyed[401]);
}
''')

    def test_ps4_header_contributes_no_tokens(self):
        compiler, env, msvc = support.compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-cpu-linear-ps4-') as directory:
            cpp = Path(directory)/'test.cpp'
            cpp.write_text('#include "'+HEADER.as_posix()+'"\nint preserved;')
            args = ['/EP',str(cpp)] if msvc else ['-E','-P',str(cpp)]
            result = subprocess.run(compiler+args,cwd=directory,env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            text = re.sub(r'^\s*#pragma once\s*$','',result.stdout,flags=re.M)
            self.assertEqual(re.findall(r'\w+|[^\s]',text),['int','preserved',';'])


if __name__ == '__main__':
    unittest.main()
