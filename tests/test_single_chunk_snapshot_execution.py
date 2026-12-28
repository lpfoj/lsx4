"""Execute production opt-in and single-chunk watcher/protection operations."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class SingleChunkSnapshot(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_title_scope_and_parent_preserved(self):
        source = (ROOT/'funnel-arm/src/video_core/page_manager.cpp').read_text()
        body = execution.block(source, 'bool ExecutorSingleChunkDescriptorSnapshotFastPathEnabled()')
        header = (ROOT/'funnel-arm/src/common/title_scoped_optimization_marker.h').read_text()
        header = header.replace('#pragma once', '').replace('#include "common/memory_patcher.h"', '')
        header = header.replace('#include <unistd.h>', '')
        prefix = r'''
#include <cassert>
#include <string>
#include <set>
#define __ANDROID__ 1
#define F_OK 0
#define ANDROID_LOG_INFO 0
template<class... A> void __android_log_print(A...){}
std::set<std::string> markers;
int access(const char* path,int){return markers.contains(path)?0:-1;}
namespace Common::MemoryPatcher {std::string g_game_serial;}
bool parent=true;
bool ExecutorSinglePageDescriptorSnapshotFastPathEnabled(){return parent;}
'''
        functions = '\n'.join(body.replace('ExecutorSingleChunkDescriptorSnapshotFastPathEnabled', 'route'+str(i))
                              for i in range(6))
        self.execute(prefix+header+functions+r'''
int main(){
 const std::string root="/data/data/app.lsx4.android/files/lsx4-home/";
 const std::string marker="run-enable-single-chunk-descriptor-snapshot-fast-path";
 markers.insert(root+marker); Common::MemoryPatcher::g_game_serial="CUSA00785";
 assert(!route0());
 markers.insert(root+"title-markers/CUSA00785/"+marker); assert(route1());
 parent=false; assert(!route2()); parent=true;
 Common::MemoryPatcher::g_game_serial="CUSA01715"; assert(!route3());
 Common::MemoryPatcher::g_game_serial="../CUSA00785"; assert(!route4());
 Common::MemoryPatcher::g_game_serial="CUSA00785";
 markers.erase(root+"title-markers/CUSA00785/"+marker); assert(!route5());
}
''')

    def test_production_track_untrack_keeps_conflicts_generation_and_permissions(self):
        source = (ROOT/'funnel-arm/src/video_core/page_manager.cpp').read_text()
        track = execution.block(source, '    DescriptorSnapshotTrackResult TryTrackDescriptorSnapshotWriteSingleChunk(')
        untrack = execution.block(source, '    bool UntrackDescriptorSnapshotWriteSingleChunk(')
        self.execute(r'''
#include <array>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <mutex>
#include <vector>
using u64=uint64_t;
constexpr size_t PAGES_PER_LOCK=64;
#define ASSERT(x) assert(x)
#define ASSERT_MSG(x,...) assert(x)
#define ANDROID_LOG_INFO 0
template<class... A> void __android_log_print(A...){}
namespace Core {enum class MemoryPermission{Read,ReadWrite};}
namespace boost::container {template<class T,size_t N> using small_vector=std::vector<T>;}
enum class DescriptorSnapshotTrackResult{Tracked,Busy,Overlap};
struct PageState {
 unsigned num_bulk_writers{},bulk_writer_overflow{},descriptor_snapshot_write_watcher{},other_watcher{};
 Core::MemoryPermission WatcherPerms() const {
  return descriptor_snapshot_write_watcher||other_watcher ? Core::MemoryPermission::Read : Core::MemoryPermission::ReadWrite;
 }
};
struct PageChunk {
 std::array<PageState,64> pages{};
 std::array<std::atomic<u64>,1> write_fault_bypass{};
 std::array<u64,1> descriptor_snapshot_conflict{};
 std::array<unsigned,64> generations{},hazards{},closes{};
};
struct Manager {
 PageChunk chunk; std::array<std::mutex,1> locks;
 unsigned lookups{};
 struct Protection{bool track;size_t first,count;Core::MemoryPermission perms;};
 std::vector<Protection> protections;
 PageChunk& EnsureChunk(size_t p){assert(p<64);++lookups;return chunk;}
 void CloseFexDeferredWriteBypassSinglePage(PageChunk& c,size_t i,size_t p,PageState&){assert(i==p);++c.closes[i];}
 void PublishWriteWatcherHazard(PageChunk& c,size_t i,PageState& s){c.hazards[i]=s.WatcherPerms()==Core::MemoryPermission::Read;}
 void AdvanceFaultGeneration(PageChunk& c,size_t i,bool w){assert(w);++c.generations[i];}
 void ProtectDescriptorSnapshotPages(bool t,size_t p,size_t n,Core::MemoryPermission v){protections.push_back({t,p,n,v});}
''' + track + untrack + r'''
};
int main(){
 for(unsigned begin=0;begin<62;++begin)for(unsigned count=2;count<=64-begin;++count){
  Manager m;
  for(unsigned p=0;p<64;++p)m.chunk.pages[p].other_watcher=(p%3)==0;
  assert(m.TryTrackDescriptorSnapshotWriteSingleChunk(begin,begin+count)==DescriptorSnapshotTrackResult::Tracked);
  assert(m.lookups==1);
  std::array<unsigned,64> protected_pages{};
  for(auto r:m.protections){assert(r.track && r.perms==Core::MemoryPermission::Read);for(size_t p=r.first;p<r.first+r.count;++p)++protected_pages[p];}
  for(unsigned p=0;p<64;++p){const bool in=p>=begin&&p<begin+count;
   assert(m.chunk.pages[p].descriptor_snapshot_write_watcher==in);
   assert(m.chunk.generations[p]==in && m.chunk.closes[p]==in);
   assert(protected_pages[p]==unsigned(in&&p%3!=0));
  }
  assert(m.TryTrackDescriptorSnapshotWriteSingleChunk(begin,begin+count)==DescriptorSnapshotTrackResult::Overlap);
  assert(m.lookups==2);
  // Simulate a real write conflict: watcher consumed, conflict exported by fault.
  m.chunk.pages[begin].descriptor_snapshot_write_watcher=0;
  m.chunk.descriptor_snapshot_conflict[0]|=u64{1}<<begin;
  assert(!m.UntrackDescriptorSnapshotWriteSingleChunk(begin,begin+count));
  assert(m.lookups==3 && m.chunk.descriptor_snapshot_conflict[0]==0);
  for(unsigned p=begin;p<begin+count;++p){
   assert(m.chunk.pages[p].descriptor_snapshot_write_watcher==0);
   assert(m.chunk.generations[p]==(p==begin?1u:2u));
  }
 }
 for(unsigned hazard=0;hazard<4;++hazard){
  Manager m;
  if(hazard==0)m.chunk.pages[8].num_bulk_writers=1;
  if(hazard==1)m.chunk.pages[8].bulk_writer_overflow=1;
  if(hazard==2)m.chunk.write_fault_bypass[0]=u64{1}<<8;
  if(hazard==3)m.chunk.descriptor_snapshot_conflict[0]=u64{1}<<8;
  assert(m.TryTrackDescriptorSnapshotWriteSingleChunk(2,12)==DescriptorSnapshotTrackResult::Busy);
  assert(m.protections.empty());
  for(unsigned p=0;p<64;++p)assert(!m.chunk.generations[p]&&!m.chunk.pages[p].descriptor_snapshot_write_watcher);
 }
 Manager clean;
 assert(clean.TryTrackDescriptorSnapshotWriteSingleChunk(2,12)==DescriptorSnapshotTrackResult::Tracked);
 assert(clean.protections.size()==1 && clean.protections[0].first==2 && clean.protections[0].count==10);
 assert(clean.UntrackDescriptorSnapshotWriteSingleChunk(2,12));
 assert(clean.protections.size()==2 && !clean.protections[1].track && clean.protections[1].perms==Core::MemoryPermission::ReadWrite);
}
''')

if __name__ == '__main__':
    unittest.main()
