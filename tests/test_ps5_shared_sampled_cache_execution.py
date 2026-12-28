"""Execute immutable retired sampled ownership; no Vulkan/device/cpp wiring."""
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT=Path(__file__).resolve().parents[1]
HEADER=ROOT/'src/executor/ps5_desktop/gen5_shared_sampled_cache.h'
PREAMBLE='#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+HEADER.as_posix()+'"\n'+r'''
#include <cassert>
#include <cstdlib>
#include <vector>
#include <limits>
using namespace Lsx4::Ps5Desktop;
unsigned allocation_countdown{};bool no_alloc{};
void* operator new(size_t size){assert(!no_alloc);if(allocation_countdown&&!--allocation_countdown)throw std::bad_alloc();
 if(auto*p=std::malloc(size?size:1))return p;throw std::bad_alloc();}
void operator delete(void*p)noexcept{std::free(p);}void operator delete(void*p,size_t)noexcept{std::free(p);}
using Key=std::array<uint64_t,24>;
struct Resource{unsigned handle{};};
std::array<unsigned,1024> destroyed{},device_destroyed{};
struct Deleter{unsigned device=7;void operator()(Resource&r)noexcept{assert(r.handle&&r.handle<destroyed.size());
 assert(++destroyed[r.handle]==1);device_destroyed[r.handle]=device;r={};}};
using Cache=Gen5SharedSampledCache<Key,Resource,Deleter>;
constexpr Gen5SharedSampledAdmission ready{true,true,true};
auto capture(std::span<const uint8_t> bytes){auto p=std::make_unique<uint8_t[]>(bytes.size());
 std::memcpy(p.get(),bytes.data(),bytes.size());return p;}
auto adopt(Cache&cache,unsigned handle,const Key&key,std::span<const uint8_t>bytes,size_t allocation=4096,uint64_t generation=11){
 auto source=capture(bytes);Resource resource{handle};auto result=cache.AdoptRetired(key,source,bytes.size(),resource,allocation,generation,ready,Deleter{});
 assert(result&&!source&&!resource.handle);return result;}
'''


class SharedSampledCache(unittest.TestCase):
    execute=support.ExactSnapshotRetry.execute

    def test_scene_capacity_is_explicit_and_admission_trims_the_instance_limit(self):
        text=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        self.assertIn('Gen5SharedGraphicsSampledCache graphics_sampled_shared_images{\n'
                      '        Gen5SharedGraphicsSampledCache::MaxLiveBytes, Gen5SharedGraphicsSampledCache::MaxLiveOwners};', text)
        adopt=support.block(text,'bool AdoptGen5SharedSampledAfterRetirement(')
        self.assertIn('i < cache.OwnerLimit()',adopt)
        self.assertIn('cache.LiveOwners() >= cache.OwnerLimit()',adopt)
        self.assertIn('graphics_sampled_shared_pins_diagnostic',adopt)
        self.assertIn('!creation_admitted',adopt)

    def test_scene_sized_owner_domain_keeps_freshness_and_original_byte_cap(self):
        self.execute(PREAMBLE+r'''
int main(){
 static_assert(Cache::DefaultLiveOwners==64 && Cache::MaxLiveOwners==256);
 static_assert(Cache::MaxLiveBytes==512u*1024u*1024u);
 Cache defaults;assert(defaults.OwnerLimit()==64);
 Cache scene(Cache::MaxLiveBytes,Cache::MaxLiveOwners);
 Key key{};std::array<uint8_t,4096> bytes{};
 // Lower-bound observed AV combat scene has97 distinct resources. This is an
 // ownership oracle, NOT a simulation of actual game cache hits or FPS.
 for(unsigned i=0;i<97;++i){key[0]=i;bytes[0]=uint8_t(i);auto pin=adopt(scene,i+1,key,bytes);}
 assert(scene.LiveOwners()==97&&scene.CachedEntries()==97&&scene.OwnerLimit()==256);
 for(unsigned pass=0;pass<3;++pass)for(unsigned i=0;i<97;++i){
  key[0]=i;bytes[0]=uint8_t(i);auto pin=scene.FindReady(key,bytes,11);assert(pin);
  bytes.back()=1;assert(!scene.FindReady(key,bytes,11));bytes.back()=0;
  assert(!scene.FindReady(key,bytes,12));
 }
 scene.ClearLookup();assert(!scene.LiveOwners()&&!scene.LiveBytes());
 for(unsigned i=1;i<=97;++i)assert(destroyed[i]==1);
 // Larger metadata capacity NEVER raises live backing credit or lets pinned
 // lookup entries buy fake credit by eviction/reset.
 Cache capped(48,256);std::array<uint8_t,1> tiny{7};key={};
 auto a=adopt(capped,200,key,tiny,15);key[0]=1;
 auto b=adopt(capped,201,key,tiny,15);key[0]=2;
 auto c=adopt(capped,202,key,tiny,15);key[0]=3;
 auto source=capture(tiny);Resource resource{203};
 assert(!capped.AdoptRetired(key,source,1,resource,15,11,ready,Deleter{}));
 capped.TrimIdleLookup(0);assert(capped.CachedEntries()==3&&capped.LiveBytes()==48);
 capped.ClearLookup();assert(capped.LiveOwners()==3&&capped.LiveBytes()==48);
 assert(!capped.AdoptRetired(key,source,1,resource,15,11,ready,Deleter{}));
 a.reset();auto d=capped.AdoptRetired(key,source,1,resource,15,11,ready,Deleter{});assert(d);
 b.reset();c.reset();capped.ClearLookup();d.reset();assert(!capped.LiveBytes());
}
''')

    def test_optional_certificate_lives_with_exact_immutable_owner_not_replacement(self):
        self.execute(PREAMBLE+r'''
int main(){Cache cache;Key key{};std::array<uint8_t,128> bytes{};
 auto old=adopt(cache,1,key,bytes);unsigned calls{};
 auto compare=[&](std::span<const uint8_t> source,Gen5MemoryContentProof& proof){
  assert(source.data()==old->Source().data());assert(proof.session==(calls?91:0));
  proof.session=91;++calls;return true;};
 auto a=cache.FindReadyCompared(key,128,11,compare);assert(a==old);
 auto b=cache.FindReadyCompared(key,128,11,compare);assert(b==old&&calls==2);
 bytes[127]=5;auto fresh=adopt(cache,2,key,bytes);assert(fresh!=old);
 assert(cache.FindReadyCompared(key,128,11,[&](auto source,Gen5MemoryContentProof&proof){
  assert(proof.session==0&&source[127]==5&&source.data()==fresh->Source().data());return true;})==fresh);
 cache.ClearLookup();assert(old->Source()[127]==0&&fresh->Source()[127]==5);
 assert(!destroyed[1]&&!destroyed[2]);a.reset();b.reset();old.reset();fresh.reset();
 assert(destroyed[1]==1&&destroyed[2]==1);}
''')

    def test_two_readonly_borrowers_full_content_identity_and_immutable_owner(self):
        self.execute(PREAMBLE+r'''
static_assert(std::is_same_v<Cache::Pin,std::shared_ptr<const Cache::Owner>>);
static_assert(std::is_same_v<decltype(std::declval<const Cache::Owner&>().ResourceValue()),const Resource&>);
int main(){
 no_alloc=true;Cache cache;no_alloc=false;assert(!cache.LiveOwners()&&!cache.LiveBytes()&&!cache.CachedEntries());
 Key key{};std::vector<uint8_t> canonical(128);for(size_t i=0;i<canonical.size();++i)canonical[i]=uint8_t(i*19);
 auto birth=adopt(cache,1,key,canonical);assert(birth->Generation()==11&&birth->SourceBytes()==128&&birth->AllocationBytes()==4096);
 assert(birth->ResourceValue().handle==1&&birth->KeyValue()==key&&cache.stats.admissions==1);
 birth.reset();no_alloc=true;
 auto draw1=cache.FindReady(key,canonical,11);assert(draw1&&cache.stats.hits==1&&cache.stats.busy_shared_hits==0);
 auto draw2=cache.FindReady(key,canonical,11);assert(draw2&&draw2.get()==draw1.get()&&cache.stats.busy_shared_hits==1);
 assert(cache.CachedEntries()==1&&cache.LiveOwners()==1&&cache.LiveBytes()==4224);
 // A lookup never removes a ready resource. Both actual consumer pins may
 // simultaneously bind its same immutable handle under the adapter contract.
 assert(draw1->ResourceValue().handle==draw2->ResourceValue().handle);
 assert(!cache.FindReady(key,canonical,12)&&!cache.FindReady(key,canonical,0));
 for(size_t i=0;i<key.size();++i){auto other=key;other[i]=1;assert(!cache.FindReady(other,canonical,11));}
 for(size_t i=0;i<canonical.size();++i){canonical[i]^=1;assert(!cache.FindReady(key,canonical,11));canonical[i]^=1;}
 assert(!cache.FindReady(key,std::span(canonical).first(127),11));assert(!cache.FindReady(key,{},11));
 assert(cache.CachedEntries()==1&&cache.LiveOwners()==1&&destroyed[1]==0);
 assert(std::memcmp(draw1->Source().data(),canonical.data(),canonical.size())==0);
 cache.ClearLookup();assert(!cache.CachedEntries()&&cache.LiveOwners()==1&&cache.LiveBytes()==4224);
 assert(draw1->ResourceValue().handle==1&&draw2->ResourceValue().handle==1);
 draw1.reset();assert(!destroyed[1]&&cache.LiveOwners()==1);draw2.reset();
 assert(destroyed[1]==1&&cache.LiveOwners()==0&&cache.LiveBytes()==0);no_alloc=false;
}
''')

    def test_exact_live_owner_and_byte_caps_clear_pinned_and_lru_credit_lifetime(self):
        self.execute(PREAMBLE+r'''
int main(){
 Key key{};std::array<uint8_t,1> fresh{0x39};Cache cache;
 std::array<Cache::Pin,64> consumers;
 constexpr size_t each=8u*1024u*1024u;
 for(unsigned i=0;i<64;++i){key[0]=i;consumers[i]=adopt(cache,1+i,key,fresh,each-1);}
 assert(cache.LiveOwners()==64&&cache.LiveBytes()==512u*1024u*1024u&&cache.CachedEntries()==64);
 key[0]=65;auto source=capture(fresh);auto*pointer=source.get();Resource resource{65};
 assert(!cache.AdoptRetired(key,source,1,resource,each-1,11,ready,Deleter{}));
 assert(source.get()==pointer&&resource.handle==65&&cache.CachedEntries()==64&&!destroyed[65]);
 cache.TrimIdleLookup(0);assert(cache.CachedEntries()==64); // Never trims busy lookup to buy budget.
 cache.ClearLookup();assert(!cache.CachedEntries()&&cache.LiveOwners()==64&&cache.LiveBytes()==64*each);
 assert(!cache.AdoptRetired(key,source,1,resource,each-1,11,ready,Deleter{}));assert(source.get()==pointer&&resource.handle==65);
 consumers[0].reset();assert(cache.LiveOwners()==63&&cache.LiveBytes()==63*each&&destroyed[1]==1);
 auto newest=cache.AdoptRetired(key,source,1,resource,each-1,11,ready,Deleter{});assert(newest&&!source&&!resource.handle);
 assert(cache.LiveOwners()==64&&cache.LiveBytes()==64*each);cache.ClearLookup();newest.reset();
 for(auto&pin:consumers)pin.reset();assert(cache.LiveOwners()==0&&cache.LiveBytes()==0);
 // Independent byte pressure cannot be bypassed by available owner slots.
 Cache small(48,3);key={};auto first=adopt(small,100,key,fresh,15);key[0]=1;auto second=adopt(small,101,key,fresh,15);
 first.reset();second.reset();key[0]=2;auto third=adopt(small,102,key,fresh,15);third.reset();
 assert(small.LiveBytes()==48&&small.LiveOwners()==3);
 key[0]=0;{auto hot=small.FindReady(key,fresh,11);assert(hot);}
 small.TrimIdleLookup(2);assert(destroyed[101]==1&&!destroyed[100]&&!destroyed[102]);
 assert(small.LiveBytes()==32&&small.LiveOwners()==2); // True destruction, not fabricated credit.
 key[0]=3;auto replacement=adopt(small,103,key,fresh,15);replacement.reset();
 small.ClearLookup();assert(!small.LiveBytes()&&!small.LiveOwners());
}
''')

    def test_refused_adoption_oom_key_certificate_size_generation_never_moves_inputs(self):
        self.execute(PREAMBLE+r'''
struct ThrowKey{unsigned value{};static inline bool fail_copy{},fail_equal{};
 ThrowKey()=default;ThrowKey(const ThrowKey&o):value(o.value){if(fail_copy)throw std::bad_alloc();}
 bool operator==(const ThrowKey&o)const{if(fail_equal)throw std::bad_alloc();return value==o.value;}};
using ThrowCache=Gen5SharedSampledCache<ThrowKey,Resource,Deleter>;
int main(){
 std::array<uint8_t,128> fresh{};Key key{};
 for(unsigned failure=1;failure<=2;++failure){Cache cache;auto source=capture(fresh);auto*before=source.get();Resource resource{200+failure};
  allocation_countdown=failure;assert(!cache.AdoptRetired(key,source,fresh.size(),resource,4096,11,ready,Deleter{}));
  allocation_countdown=0;assert(source.get()==before&&resource.handle==200+failure&&!cache.CachedEntries()&&!cache.LiveOwners()&&!cache.LiveBytes());
  assert(!destroyed[200+failure]);Deleter{}(resource);}
 Cache cache(8192,2);auto old=adopt(cache,220,key,fresh,1024);old.reset();
 auto source=capture(fresh);auto*before=source.get();Resource resource{221};
 std::unique_ptr<uint8_t[]> absent;
 assert(!cache.AdoptRetired(key,absent,fresh.size(),resource,1024,11,ready,Deleter{}));
 assert(!absent&&resource.handle==221&&cache.CachedEntries()==1);
 for(auto cert:{Gen5SharedSampledAdmission{false,true,true},Gen5SharedSampledAdmission{true,false,true},
                 Gen5SharedSampledAdmission{true,true,false}}){
  assert(!cache.AdoptRetired(key,source,fresh.size(),resource,1024,11,cert,Deleter{}));
  assert(source.get()==before&&resource.handle==221&&cache.CachedEntries()==1&&cache.LiveOwners()==1);}
 for(auto generation:{uint64_t(0)})assert(!cache.AdoptRetired(key,source,fresh.size(),resource,1024,generation,ready,Deleter{}));
 for(auto n:{size_t(0),size_t(8193),std::numeric_limits<size_t>::max()})
  assert(!cache.AdoptRetired(key,source,n,resource,1024,11,ready,Deleter{}));
 for(auto n:{size_t(0),size_t(8193),std::numeric_limits<size_t>::max()})
  assert(!cache.AdoptRetired(key,source,fresh.size(),resource,n,11,ready,Deleter{}));
 allocation_countdown=1;assert(!cache.AdoptRetired(key,source,fresh.size(),resource,1024,11,ready,Deleter{}));allocation_countdown=0;
 assert(source.get()==before&&resource.handle==221&&cache.CachedEntries()==1&&cache.LiveOwners()==1&&!destroyed[220]);
 {auto pin=cache.FindReady(key,fresh,11);assert(pin&&pin->ResourceValue().handle==220);}
 ThrowCache throwing;ThrowKey k;ThrowKey::fail_copy=true;
 assert(!throwing.AdoptRetired(k,source,fresh.size(),resource,1024,11,ready,Deleter{}));ThrowKey::fail_copy=false;
 assert(source.get()==before&&resource.handle==221&&!throwing.CachedEntries()&&!destroyed[221]);
 auto ok=throwing.AdoptRetired(k,source,fresh.size(),resource,1024,11,ready,Deleter{9});assert(ok&&!source&&!resource.handle);
 source=capture(fresh);before=source.get();resource={222};ThrowKey::fail_equal=true;
 assert(!throwing.AdoptRetired(k,source,fresh.size(),resource,1024,11,ready,Deleter{}));
 assert(!throwing.FindReady(k,fresh,11));ThrowKey::fail_equal=false;
 assert(source.get()==before&&resource.handle==222&&throwing.CachedEntries()==1&&throwing.LiveOwners()==1);
 Deleter{}(resource);throwing.ClearLookup();ok.reset();assert(destroyed[221]==1&&device_destroyed[221]==9);
}
''')

    def test_changed_immutable_versions_and_by_value_deletion_outlive_lookup(self):
        self.execute(PREAMBLE+r'''
int main(){
 Key key{};std::array<uint8_t,16> fresh{};Cache::Pin old_version,new_version;
 {Cache cache(65536,8);auto source=capture(fresh);Resource resource{300};Deleter route{31};
  old_version=cache.AdoptRetired(key,source,16,resource,1024,11,ready,route);route.device=99;
  assert(old_version&&!source&&!resource.handle);fresh[15]=7;assert(!cache.FindReady(key,fresh,11));
  source=capture(fresh);resource={301};new_version=cache.AdoptRetired(key,source,16,resource,1024,11,ready,Deleter{32});
  assert(new_version&&cache.LiveOwners()==2&&cache.CachedEntries()==1);
  auto current=cache.FindReady(key,fresh,11);assert(current.get()==new_version.get());
  assert(old_version->Source()[15]==0&&new_version->Source()[15]==7&&old_version->ResourceValue().handle==300);
  cache.ClearLookup();assert(cache.LiveOwners()==2);current.reset();}
 assert(!destroyed[300]&&!destroyed[301]);old_version.reset();new_version.reset();
 assert(destroyed[300]==1&&destroyed[301]==1&&device_destroyed[300]==31&&device_destroyed[301]==32);
 Cache original(128,1);key[0]=1;auto pin=adopt(original,310,key,fresh,16);
 Cache moved(std::move(original));assert(original.CachedEntries()==0&&moved.CachedEntries()==1&&moved.LiveOwners()==1);
 assert(!original.FindReady(key,fresh,11));
 moved=Cache{};assert(moved.CachedEntries()==0&&moved.LiveOwners()==1&&moved.LiveBytes()==32);
 auto source=capture(fresh);auto*before=source.get();Resource resource{311};
 assert(!moved.AdoptRetired(key,source,16,resource,16,11,ready,Deleter{}));
 assert(source.get()==before&&resource.handle==311&&moved.CachedEntries()==0);
 pin.reset();assert(destroyed[310]==1&&moved.LiveOwners()==0);
 auto replacement=moved.AdoptRetired(key,source,16,resource,16,11,ready,Deleter{});assert(replacement);
 moved.ClearLookup();replacement.reset();assert(destroyed[311]==1&&!moved.LiveBytes());
}
''')

    def test_ps4_header_contributes_no_tokens(self):
        compiler,env,msvc=support.compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-shared-sampled-ps4-') as directory:
            cpp=Path(directory)/'test.cpp';cpp.write_text('#include "'+HEADER.as_posix()+'"\nint preserved;')
            args=['/EP',str(cpp)] if msvc else ['-E','-P',str(cpp)]
            result=subprocess.run(compiler+args,cwd=directory,env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            text=re.sub(r'^\s*#pragma once\s*$','',result.stdout,flags=re.M)
            self.assertEqual(re.findall(r'\w+|[^\s]',text),['int','preserved',';'])


if __name__=='__main__':unittest.main()
