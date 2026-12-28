"""Execute generation/alias/fresh atomic handle validation, including ABA races."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT=Path(__file__).resolve().parents[1]
SRC=ROOT/'src/executor/ps5_desktop'
PREAMBLE='#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+(SRC/'gen5_object_lookup_cache.h').as_posix()+'"\n'+r'''
#include <cassert>
#include <mutex>
#include <thread>
#include <map>
using namespace Lsx4::Ps5Desktop;
struct Object {unsigned identity{};};
'''

class ObjectLookupCache(unittest.TestCase):
    execute=support.ExactSnapshotRetry.execute

    def test_full_epoch_identity_fresh_permission_alias_aba_and_weak_lifetime(self):
        self.execute(PREAMBLE+r'''
int main(){Gen5ObjectLookupEpoch epoch;Gen5ObjectLookupCache<Object,2> cache;
 auto first=std::make_shared<Object>(Object{1});uint64_t pointed=80;unsigned reads{};bool readable=true;
 auto read=[&](uint64_t at,uint64_t&value){assert(at==40);++reads;value=pointed;return readable;};
 cache.Remember(40,80,epoch.Read(),first);assert(cache.Find(40,epoch,read)==first&&reads==1);
 readable=false;assert(!cache.Find(40,epoch,read));readable=true;
 pointed=81;assert(!cache.Find(40,epoch,read));pointed=80;
 {Gen5ObjectLookupEpoch::Mutation writer(epoch);auto before=reads;
  assert(!cache.Find(40,epoch,read)&&reads==before);}
 assert(!cache.Find(40,epoch,read)); // Same pointer after destroy/recreate is NOT same epoch.
 auto second=std::make_shared<Object>(Object{2});cache.Remember(40,80,epoch.Read(),second);
 assert(cache.Find(40,epoch,read)==second);first.reset();second.reset();
 assert(!cache.Find(40,epoch,read)); // Cached weak owner cannot keep the object alive.
 auto third=std::make_shared<Object>(Object{3});cache.Remember(40,80,epoch.Read(),third);
 assert(!cache.Find(40,epoch,[&](uint64_t,uint64_t&v){v=80;Gen5ObjectLookupEpoch::Mutation writer(epoch);return true;}));
 assert(!cache.Find(0,epoch,read));
}
''')

    def test_actual_runtime_lookup_hit_skips_only_metadata_lock_not_fresh_slot_or_fallback(self):
        text=(SRC/'runtime_api.cpp').read_text()
        body=support.block(text,'std::shared_ptr<GuestMutex> FindOrCreateGuestMutex(')
        self.execute(PREAMBLE+r'''
#define __ANDROID__ 1
#include <cstring>
struct GuestMutex{unsigned identity{};};
struct CountMutex{std::mutex actual;unsigned locks{};void lock(){actual.lock();++locks;}void unlock(){actual.unlock();}};
struct Runtime{CountMutex mutex;std::atomic<bool>shutdown_requested{};
 std::map<uint64_t,std::shared_ptr<GuestMutex>>guest_mutexes;}g_runtime;
Gen5ObjectLookupEpoch g_ps5_mutex_lookup_epoch;std::atomic<bool>g_ps5_mutex_lookup_cache_selected{true};
alignas(8)uint64_t slot=80;bool readable=true,cached_mapping=true;unsigned reads{},begins{},ends{};
constexpr unsigned LSX4_PS5_GUEST_READ=1,ANDROID_LOG_INFO=1;
template<class...T>int __android_log_print(T...){return 0;}
bool GuestCopyLeaseEnabled(){return true;}
struct GuestMappingRegistry{static void BeginCopy(){++begins;}static void EndCopy(){++ends;}};
bool HasFastCachedAccess(uint64_t,size_t,unsigned){return readable&&cached_mapping;}
bool GuestReadU64Locked(uint64_t at,uint64_t&out){assert(at==(uint64_t)&slot);++reads;
 if(!readable)return false;out=std::atomic_ref<uint64_t>(slot).load(std::memory_order_acquire);return true;}
'''+body+r'''
int main(){auto address=(uint64_t)&slot;auto object=std::make_shared<GuestMutex>(GuestMutex{1});
 g_runtime.guest_mutexes[80]=object;g_runtime.guest_mutexes[address]=object;
 assert(FindOrCreateGuestMutex(address)==object&&g_runtime.mutex.locks==1&&reads==1);
 assert(FindOrCreateGuestMutex(address)==object&&g_runtime.mutex.locks==1&&reads==1&&begins==ends);
 cached_mapping=false;assert(FindOrCreateGuestMutex(address)==object&&g_runtime.mutex.locks==2);cached_mapping=true;
 readable=false;assert(FindOrCreateGuestMutex(address)==object&&g_runtime.mutex.locks==3);readable=true;
 auto replacement=std::make_shared<GuestMutex>(GuestMutex{2});
 {std::lock_guard lock(g_runtime.mutex);Gen5ObjectLookupEpoch::Mutation mutation(g_ps5_mutex_lookup_epoch);
  g_runtime.guest_mutexes[80]=replacement;g_runtime.guest_mutexes[address]=replacement;}
 auto locks=g_runtime.mutex.locks;assert(FindOrCreateGuestMutex(address)==replacement&&g_runtime.mutex.locks==locks+1);
 assert(FindOrCreateGuestMutex(address)==replacement&&g_runtime.mutex.locks==locks+1);
 g_ps5_mutex_lookup_cache_selected=false;assert(FindOrCreateGuestMutex(address)==replacement&&g_runtime.mutex.locks==locks+2);
 g_ps5_mutex_lookup_cache_selected=true;g_runtime.shutdown_requested=true;
 assert(FindOrCreateGuestMutex(address)==replacement&&g_runtime.mutex.locks==locks+3);
 assert(!FindOrCreateGuestMutex(0)&&begins==ends);
}
''')

    def test_all_original_registry_mutations_are_invalidated_before_change(self):
        text=(SRC/'runtime_api.cpp').read_text()
        init=support.block(text,'bool TryInitializeGuestMutex(')
        destroy=support.block(text,'bool TryGuestMutexOperation(')
        self.assertLess(init.index('Gen5ObjectLookupEpoch::Mutation'),init.index('PublishPs5GuestMutexHandleLocked(address, object_address)'))
        self.assertLess(destroy.index('Gen5ObjectLookupEpoch::Mutation'),destroy.index('g_runtime.guest_mutexes.erase(address)'))
        self.assertEqual(text.count('g_runtime.guest_mutexes.clear();'),2)
        for chunk in text.split('g_runtime.guest_mutexes.clear();')[:-1]:
            self.assertIn('Gen5ObjectLookupEpoch::Mutation mutex_mutation{g_ps5_mutex_lookup_epoch};',chunk[-450:])
        self.assertIn('title == "PPSA28997" &&\n            Lsx4::Ps5Desktop::Ps5TitleScopedDiagnosticEnabled("diag-ps5-mutex-lookup-cache-scoped")',text)

    def test_concurrent_reused_alias_never_returns_an_owner_from_an_earlier_stable_epoch(self):
        self.execute(PREAMBLE+r'''
int main(){Gen5ObjectLookupEpoch epoch;std::mutex mutex;std::atomic<bool>done{};
 std::atomic<uint64_t>slot{80};auto current=std::make_shared<Object>(Object{1});
 std::array<std::thread,4> readers;std::atomic<unsigned>hits{};
 for(auto&t:readers)t=std::thread([&]{Gen5ObjectLookupCache<Object>cache;
  while(!done.load(std::memory_order_acquire)){
   auto before=epoch.Read();
   auto object=cache.Find(40,epoch,[&](uint64_t,uint64_t&out){out=slot.load(std::memory_order_acquire);return true;});
   auto after=epoch.Read();
   if(object){++hits;if(before==after&&Gen5ObjectLookupEpoch::Stable(after))assert(object->identity==after/2);}
   else {std::lock_guard lock(mutex);cache.Remember(40,80,epoch.Read(),current);}
  }});
 for(unsigned id=2;id<=10000;++id){
  std::lock_guard lock(mutex);Gen5ObjectLookupEpoch::Mutation mutation(epoch);
  current=std::make_shared<Object>(Object{id});slot.store(80,std::memory_order_release);
 }
 // Ensure each reader also sees a stable final generation.
 for(unsigned i=0;i<10000;++i)std::this_thread::yield();
 done.store(true,std::memory_order_release);for(auto&t:readers)t.join();assert(hits>0);
}
''')

if __name__=='__main__':unittest.main()
