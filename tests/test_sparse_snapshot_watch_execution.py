"""Execute the production upload transaction with deterministic ownership doubles."""
from pathlib import Path
import unittest
from test_exact_snapshot_retry_execution import ExactSnapshotRetry, block

ROOT = Path(__file__).resolve().parents[1]

class SparseSnapshotWatch(ExactSnapshotRetry):

    test_exact_retry_does_not_dirty_two_gigabytes = None
    test_production_untrack_exports_before_consuming_conflicts = None

    def transaction_source(self, enabled):
        text = (ROOT/'funnel-arm/src/video_core/buffer_cache/memory_tracker.h').read_text()
        function = block(text, '    SnapshotTransactionResult ForEachUploadRange(')
        return r'''
#include <algorithm>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <limits>
#include <span>
#include <utility>
#include <vector>
#define __ANDROID__ 1
#define ANDROID_LOG_INFO 4
int __android_log_print(int,const char*,const char*,...){return 0;}
using u64=uint64_t; using u8=uint8_t; using VAddr=u64;
bool requested=REQUESTED;
namespace Common { bool TitleScopedOptimizationMarkerEnabled(const char*) { return requested; } }
namespace boost::container {template<class T,int N> using small_vector=std::vector<T>;}
template<class F> struct Exit {F f; ~Exit(){f();}};
struct ExitTag {template<class F> auto operator+(F f){return Exit<F>{f};}};
#define JOIN2(a,b) a##b
#define JOIN(a,b) JOIN2(a,b)
#define SCOPE_EXIT auto JOIN(exit_,__LINE__)=ExitTag{}+[&]()
enum class Type {CPU,GPU};
enum class SnapshotOwnership {Host,Gpu};
enum class SnapshotTransactionResult {Complete,NoUpload,GpuDirty,Busy,Overlap,Unsupported,Invalid,CopyFailed};
enum class DescriptorSnapshotTrackResult {Tracked,Busy,Overlap,Unsupported,Invalid};
SnapshotTransactionResult SnapshotTrackFailureResult(DescriptorSnapshotTrackResult r){
 switch(r){case DescriptorSnapshotTrackResult::Busy:return SnapshotTransactionResult::Busy;
 case DescriptorSnapshotTrackResult::Overlap:return SnapshotTransactionResult::Overlap;
 case DescriptorSnapshotTrackResult::Unsupported:return SnapshotTransactionResult::Unsupported;
 default:return SnapshotTransactionResult::Invalid;}}
u64 NextSnapshotOwnershipStamp(SnapshotOwnership){return 7;}
void RecordDescriptorProtectionCohortTransaction(u64){}
using Ranges=std::vector<std::pair<VAddr,u64>>;
struct Lock {bool held=false;void lock(){assert(!held);held=true;}void unlock(){assert(held);held=false;}};
struct RegionBits {};
struct RegionManager {
 inline static bool hash=false;
 Lock lock; u64 base=0x1000000000ULL, length=2ULL*1024*1024*1024;
 bool gpu=false,cpu=true; Ranges dirty{{base+4096,4096}}, cleared, marked;
 static bool HashMode(){return hash;} static u64 HotStickyDroppedPages(){return 0;}
 static void NoteWrittenDrops(u64){}
 u64 GetCpuAddr() const{return base;}
 template<Type T> bool IsRegionModified(u64,u64){assert(lock.held); if constexpr(T==Type::GPU)return gpu;return cpu;}
 bool IsRegionSnapshotStale(u64,u64){assert(lock.held);return !dirty.empty();}
 bool HasGpuDirtyUploadOverlap(u64,u64){assert(lock.held);return gpu;}
 void DemoteReadOnlyStreaming(u64,u64){assert(lock.held);}
 void ForEachUploadRangeReadOnly(u64,u64,bool,auto f){assert(lock.held); for(auto [a,n]:dirty)f(a,n);}
 void ForEachUploadRange(u64,u64,auto f){assert(lock.held); for(auto [a,n]:dirty)f(a,n);}
 RegionBits CaptureCpuUploadMask(u64,u64){return {};}
 u64 CommitReadOnlyStreamingUpload(u64,u64,RegionBits){assert(lock.held);return 0;}
 void ClearSnapshotStale(u64 a,u64 n){assert(lock.held);cleared.emplace_back(a,n);}
 void MarkSnapshotStale(u64 a,u64 n,u64=0){assert(lock.held);marked.emplace_back(a,n);}
 void SetSnapshotOwnershipStamp(u64,u64,u64){}
 template<Type T,bool> void ChangeRegionState(u64,u64,u64=0){assert(lock.held);}
 template<Type,bool> void ForEachModifiedRange(u64,u64,auto){}
};
struct Tracker {
 RegionManager* m; Ranges tracked, untracked; bool conflict=false;
 int fail_at=-1; DescriptorSnapshotTrackResult failure=DescriptorSnapshotTrackResult::Busy;
 DescriptorSnapshotTrackResult TryTrackDescriptorSnapshotWrite(u64 a,u64 n){
  assert(m->lock.held); if(int(tracked.size())==fail_at)return failure;
  tracked.emplace_back(a,n);return DescriptorSnapshotTrackResult::Tracked;}
 bool UntrackDescriptorSnapshotWrite(u64 a,u64 n,Ranges* conflicts=nullptr){
  assert(m->lock.held); untracked.emplace_back(a,n);
  if(conflict && conflicts)conflicts->emplace_back(a,4096);return !conflict;}
 void UpdateGpuDirtyPages(u64,u64,bool){assert(m->lock.held);}
};
struct MemoryTracker {
 RegionManager m; Tracker storage{&m}; Tracker* tracker=&storage;
 template<bool> void IteratePages(u64 a,u64 n,auto f){f(&m,a-m.base,n);}
 void DropHashTrackedRange(u64,u64){}
 bool RangeFullyHotSticky(u64,u64){return false;}
 bool VerifyHashTrackedRange(u64,u64){return true;}
 bool TrackNonStickyRuns(u64,u64,Ranges&){return false;}
 bool UntrackSubranges(Ranges&){return true;}
''' .replace('REQUESTED', 'true' if enabled else 'false') + function + r'''
};
u64 bytes(const Ranges& r){u64 n=0;for(auto [a,b]:r)n+=b;return n;}
SnapshotTransactionResult run(MemoryTracker& t,bool alias_free=true,bool written=false,
 bool stable=false,bool copy_ok=true,Ranges full={},Ranges aliases={}){
 if(full.empty())full={{t.m.base,t.m.length}};
 return t.ForEachUploadRange(t.m.base,t.m.length,written,stable,nullptr,full,aliases,
  [&](u64 a,u64 n){
   assert(t.m.lock.held);
   // Every byte we copy must have an active write watcher, not merely a plan.
   assert(std::ranges::any_of(t.storage.tracked,[&](auto r){return r.first<=a && a-r.first<=r.second && n<=r.second-(a-r.first);}));
  },[&]{assert(t.m.lock.held);return copy_ok;},alias_free);
}
int main(){
 MemoryTracker t; assert(run(t)==SnapshotTransactionResult::Complete);
 assert(!t.m.lock.held);
 assert(bytes(t.storage.tracked)==(requested?4096:t.m.length));
 assert(t.storage.tracked==t.storage.untracked);
 assert(bytes(t.m.cleared)==(requested?4096:t.m.length));
 for(int mode=0;mode<4;++mode){
  MemoryTracker other; RegionManager::hash=mode==3;
  assert(run(other,mode!=0,mode==1,mode==2)==SnapshotTransactionResult::Complete);
  assert(bytes(other.storage.tracked)==other.m.length);
  RegionManager::hash=false;
 }
 MemoryTracker gpu;gpu.m.gpu=true;
 assert(run(gpu)==SnapshotTransactionResult::GpuDirty && gpu.storage.tracked.empty());
 MemoryTracker bad;bad.storage.fail_at=0;
 assert(run(bad)==SnapshotTransactionResult::Busy && bad.m.cleared.empty());
 bad.storage.failure=DescriptorSnapshotTrackResult::Unsupported;
 assert(run(bad)==SnapshotTransactionResult::Unsupported && !bad.m.lock.held);
 bad.storage.failure=DescriptorSnapshotTrackResult::Overlap;
 assert(run(bad)==SnapshotTransactionResult::Overlap && !bad.m.lock.held);
 MemoryTracker torn;torn.storage.conflict=true;
 assert(run(torn)==SnapshotTransactionResult::Busy && torn.m.cleared.empty());
 assert(bytes(torn.m.marked)==4096);
 MemoryTracker failed;
 assert(run(failed,true,false,false,false)==SnapshotTransactionResult::CopyFailed);
 assert(failed.m.cleared.empty() && failed.storage.tracked==failed.storage.untracked);
 if(requested){
  MemoryTracker two;two.m.dirty.push_back({two.m.base+16384,4096});two.storage.fail_at=1;
  assert(run(two)==SnapshotTransactionResult::Busy);
  assert(two.storage.tracked==two.storage.untracked && two.m.cleared.empty() && !two.m.lock.held);
  MemoryTracker empty;empty.m.dirty.clear();empty.m.cpu=false;
  assert(run(empty)==SnapshotTransactionResult::NoUpload && empty.storage.tracked.empty());
  // Incomplete coverage never installs a partial sparse plan: legacy path.
  MemoryTracker uncovered; Ranges small{{uncovered.m.base,4096}};
  uncovered.storage.fail_at=0;
  assert(run(uncovered,true,false,false,true,small)==SnapshotTransactionResult::Busy);
  // Two disjoint dirty runs clear exactly those runs, not the clean gap.
  MemoryTracker gap;gap.m.dirty.push_back({gap.m.base+16384,4096});
  assert(run(gap)==SnapshotTransactionResult::Complete);
  assert(gap.m.cleared==gap.m.dirty && bytes(gap.storage.tracked)==8192);
 }
}
'''

    def test_enabled_production_transaction(self):
        self.execute(self.transaction_source(True))

    def test_disabled_production_transaction(self):
        self.execute(self.transaction_source(False))

    def test_scope_and_guard_order(self):
        text = (ROOT/'funnel-arm/src/video_core/buffer_cache/memory_tracker.h').read_text()
        start = text.index('static const bool sparse_snapshot_requested')
        self.assertTrue(text[:start].rstrip().endswith('#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)'))
        section = text[start:text.index('#endif', start)]
        self.assertIn('TitleScopedOptimizationMarkerEnabled', section)
        self.assertIn('exact_snapshot_retry', section)
        self.assertIn('!stable_read_only_candidate', section)
        body = block(text, '    SnapshotTransactionResult ForEachUploadRange(')
        self.assertLess(body.index('manager->lock.lock()'), body.index('sparse_snapshot_requested'))
        self.assertLess(body.index('if (gpu_conflict)'), body.index('sparse_snapshot_requested'))
        self.assertLess(body.index('TryTrackDescriptorSnapshotWrite'), body.index('slice.manager->ForEachUploadRange('))

if __name__ == '__main__':
    unittest.main()
