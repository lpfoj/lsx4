"""Bounded FEX writes preserve only never-watched pages, never resurrect dirtiness."""
import unittest
from tests import test_ps5_amm_immutable_page_watch_execution as watch
from tests import test_exact_snapshot_retry_execution as support

ROOT = watch.ROOT


class SynchronousInputWatch(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_real_page_authority_preserves_unseen_not_dirty_or_escaped(self):
        self.execute(watch.PREAMBLE + r'''
int main(){Watch w;Model m;start(w,m);views(w);Gen5MemoryContentProof p;
 assert(!w.BeforeSynchronousWriteVirtual(UINT64_MAX-1,4));
 assert(w.BeforeSynchronousWriteVirtual(base+16384+7,8));
 assert(m.calls==0); // No protection operation or fake clean certificate.
 data[7]=source[7]=9;
 assert(w.Compare(base,expected(),p)==true&&w.stats.comparisons==1);
 assert(w.Compare(base,expected(),p)==true&&w.stats.certified==1);
 assert(w.BeforeSynchronousWriteVirtual(base+16384+7,8));
 assert(m.Rights(base)==3&&m.Rights(base+16384)==3);
 data[7]=4;
 unsigned compares{};
 auto compare=[&](uint64_t a,std::span<const uint8_t> e){++compares;
  return std::memcmp(reinterpret_cast<const void*>(a),e.data(),e.size())==0;};
 assert(w.CompareRegions(base,expected(),p,compare,true)==false);
 data[7]=9;assert(w.CompareRegions(base,expected(),p,compare,true)==true);
 const auto before=compares;
 assert(w.BeforeSynchronousWriteVirtual(base,4096));
 assert(w.CompareRegions(base,expected(),p,compare,true)==true&&compares>before);
 assert(w.stats.armed_pages==1); // A dirty page NEVER becomes watchable again.
 assert(w.ExposeVirtual(base+4096,4096));
 assert(w.BeforeSynchronousWriteVirtual(base+4096,4096));
 Gen5MemoryContentProof escaped;
 assert(!w.Compare(base+4096,expected(),escaped).has_value());
 assert(w.stats.armed_pages==1); // Unknown pointer escape stays permanent.
}
''')

    def test_production_access_keeps_full_owner_rights_and_output_admission(self):
        text = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        helper = support.block(text, 'bool HasPs5FexSynchronousAccessLocked(')
        start = text.index('std::int32_t AcquirePs5FexGuestMemoryLease(')
        acquire = text[start:text.index('\nvoid ReleasePs5FexGuestMemoryLease(', start)]
        lease = support.block(text, 'struct Ps5FexGuestMemoryLease {') + ';'
        watch_header = (ROOT/'src/executor/ps5_desktop/amm_immutable_page_watch.h').as_posix()
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "' + watch_header + '"\n' + r'''
#define __ANDROID__ 1
#define LSX4_PS5_DESKTOP_PATH 1
#include <cstdint>
#include <mutex>
#include <new>
#include <atomic>
#include <cassert>
constexpr unsigned LSX4_FEX_GUEST_MEMORY_ACCESS_READ=1,LSX4_FEX_GUEST_MEMORY_ACCESS_WRITE=2,
 LSX4_FEX_GUEST_MEMORY_ACCESS_NO_HOST_REENTRY=4,LSX4_PS5_GUEST_READ=1,LSX4_PS5_GUEST_WRITE=2;
constexpr int LSX4_FEX_STATUS_INVALID_ARGUMENT=1,LSX4_FEX_STATUS_BACKEND_FAILURE=2,
 LSX4_FEX_STATUS_NOT_FOUND=3,LSX4_FEX_STATUS_OK=0,ANDROID_LOG_INFO=4;
template<class...T>void __android_log_print(T...){}
bool selected{},permitted=true,owner=true,output=true,watch_ok=true;
unsigned escapes{},sync_writes{},output_calls{};
struct Mapping{uint64_t owner_token=17;}mapping;
struct Registry{Mapping*Find(uint64_t a,uint64_t n,unsigned rights){
 return permitted&&a==4096&&n==32&&rights==3?&mapping:nullptr;}};
struct{std::mutex mutex;Registry mappings;}g_runtime;
namespace Lsx4::Ps5Desktop {bool Gen5CommandAdmitsOwner(uint64_t token){return owner&&token==17;}}
bool RangeIsRepresentable(uint64_t a,uint64_t n){return n&&a<=UINT64_MAX-n;}
bool Ps5OutputBeforeHostExposureLocked(uint64_t,uint64_t){++output_calls;return output;}
struct{bool BeforeSynchronousWriteVirtual(uint64_t,uint64_t){++sync_writes;return watch_ok;}}g_ps5_immutable_pages;
struct GpuGuestMemoryContext{static bool SynchronousInputWatchSelected(){return selected;}};
bool HasAccessLocked(uint64_t,uint64_t,unsigned,Lsx4::Ps5Desktop::AmmImmutablePageWatch::ExposureReason reason){
 assert(reason==Lsx4::Ps5Desktop::AmmImmutablePageWatch::ExposureReason::FexBorrowedPointer);++escapes;return true;}
''' + lease + helper + acquire + r'''
void release(uint64_t token){delete reinterpret_cast<Ps5FexGuestMemoryLease*>(token);}
int main(){uint64_t token{};
 assert(AcquirePs5FexGuestMemoryLease(nullptr,4096,32,7,&token)==0);
 assert(escapes==1&&!sync_writes);release(token);token=0;
 selected=true;
 assert(AcquirePs5FexGuestMemoryLease(nullptr,4096,32,3,&token)==0);
 assert(escapes==2&&!sync_writes);release(token);token=0;
 assert(AcquirePs5FexGuestMemoryLease(nullptr,4096,32,7,&token)==0);
 assert(escapes==2&&sync_writes==1&&output_calls==1);release(token);token=0;
 owner=false;assert(AcquirePs5FexGuestMemoryLease(nullptr,4096,32,7,&token)==3&&!token);owner=true;
 permitted=false;assert(AcquirePs5FexGuestMemoryLease(nullptr,4096,32,7,&token)==3);permitted=true;
 output=false;assert(AcquirePs5FexGuestMemoryLease(nullptr,4096,32,7,&token)==3);output=true;
 watch_ok=false;assert(AcquirePs5FexGuestMemoryLease(nullptr,4096,32,7,&token)==3);watch_ok=true;
 assert(AcquirePs5FexGuestMemoryLease(nullptr,4096,31,7,&token)==3);
 assert(AcquirePs5FexGuestMemoryLease(nullptr,4096,32,8,&token)==1);
 assert(AcquirePs5FexGuestMemoryLease(nullptr,4096,32,7,nullptr)==1);
 assert(g_runtime.mutex.try_lock());g_runtime.mutex.unlock(); // Every refused lease released its lock.
}
''')


if __name__ == '__main__':
    unittest.main()
