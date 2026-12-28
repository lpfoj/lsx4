"""Execute the production clean-GC decision and verify re-upload after recreation."""
from pathlib import Path
import unittest
from tests.test_exact_snapshot_retry_execution import ExactSnapshotRetry, block

ROOT = Path(__file__).resolve().parents[1]


class BufferCleanEviction(unittest.TestCase):
    execute = ExactSnapshotRetry.execute

    def test_clean_recreation_reuploads_but_dirty_and_bda_owners_stay(self):
        source = (ROOT/'funnel-arm/src/video_core/buffer_cache/buffer_cache.cpp').read_text()
        gc = source[source.index('void BufferCache::RunGarbageCollector('):]
        decision = block(gc, 'const auto clean_up =') + ';'
        self.assertIn('#if defined(__ANDROID__) && !defined(LSX4_PS5_DESKTOP_PATH)', decision)
        self.assertNotIn('MarkSnapshotRangesStale', block(source, 'void BufferCache::JoinOverlap('))
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <utility>
using u64 = uint64_t; using VAddr = u64; using BufferId = unsigned;
#define __ANDROID__ 1
struct Buffer {
    u64 CpuAddr() const { return 0x290000000ull; }
    u64 SizeBytes() const { return 65536; }
};
struct Tracker {
    bool gpu=false, stale=false;
    bool IsRegionGpuModified(u64,u64) { return gpu; }
    template<class R> void MarkSnapshotRangesStale(const R& ranges) {
        assert(!gpu);
        assert(ranges.size()==1);
        assert(ranges[0].first==0x290000000ull && ranges[0].second==65536);
        stale=true;
    }
};
int main() {
    int remaining_deletions=1, remaining_candidates=4;
    u64 dirty_retained=0, bda_identity_retained=0, clean_evicted=0;
    bool pending=false, protect_a750_bda_identity=false, deleted=false;
    int touches=0;
    std::array<Buffer,1> slot_buffers;
    struct Ledger { bool dirty=false; bool Intersects(u64,u64) { return dirty; } } gpu_modified_ranges;
    Tracker tracker;
    auto* memory_tracker=&tracker;
    auto HasPendingReadback=[&](u64,u64){return pending;};
    auto TouchBuffer=[&](const Buffer&){++touches;};
    auto DeleteBuffer=[&](unsigned){deleted=true;};
    DECISION
    pending=true; assert(!clean_up(0)); assert(!deleted && !tracker.stale);
    pending=false; gpu_modified_ranges.dirty=true;
    assert(!clean_up(0)); assert(!deleted && !tracker.stale);
    gpu_modified_ranges.dirty=false; tracker.gpu=true;
    assert(!clean_up(0)); assert(!deleted && !tracker.stale);
    tracker.gpu=false; protect_a750_bda_identity=true;
    assert(!clean_up(0)); assert(!deleted && !tracker.stale);
    remaining_candidates=1; protect_a750_bda_identity=false;
    assert(!clean_up(0)); assert(deleted && clean_evicted==1);
    // New Vulkan allocations have no old contents. A clean tracker alone
    // cannot justify skipping the upload into the newly created allocation.
    std::array<int,4> cpu{1,2,3,4}, recreated_gpu{};
    if (tracker.stale) recreated_gpu=cpu;
    assert(recreated_gpu==cpu);
    assert(dirty_retained==3 && bda_identity_retained==1 && touches==4);
    assert(clean_up(0)); // exhausted budget must not evict a second time
}
'''.replace('DECISION', decision))


if __name__ == '__main__':
    unittest.main()
