"""Execute actual DMEM allocation/query, split/carve/merge and physical-area model.

Only platform backing creation and locks are supplied by this host harness.
No device memory or title-specific assumptions are involved.
"""
from pathlib import Path
import os, subprocess, tempfile, unittest
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT=Path(os.environ.get('LSX4_DMEM_ROOT',Path(__file__).resolve().parents[1]))

def extract(text, signature):
    begin=text.index(signature); cur=text.index('{',begin)+1; depth=1
    while depth:
        depth+=(text[cur]=='{')-(text[cur]=='}');cur+=1
    return text[begin:cur]

PRE=r'''
#define NOMINMAX
#include <algorithm>
#include <cstdint>
#include <limits>
#include <map>
#include <mutex>
#include <shared_mutex>
#include <stdexcept>
#include <tuple>
#include <vector>
#include <iostream>
using u64=std::uint64_t; using u32=std::uint32_t; using PAddr=u64; using s32=std::int32_t;
constexpr u64 operator""_KB(unsigned long long x){return x*1024;}
constexpr int ORBIS_OK=0,ORBIS_KERNEL_ERROR_EINVAL=22;
static void require(bool ok,const char*why){if(!ok)throw std::runtime_error(why);}
#define ASSERT_MSG(v,...) require(v,"production carve/split invariant")
#define ASSERT(v) require(v,"production split invariant")
#define LOG_ERROR(...)
#define __ANDROID__ 1
#define F_OK 0
static int access(const char*,int){return -1;}
struct Backing {
 std::vector<std::pair<PAddr,u64>> created;
 bool CreateDmaSegment(PAddr p,u64 n){created.emplace_back(p,n);return true;}
};
'''
CLASS=r'''
struct MemoryManager {
 using PhysMap=std::map<PAddr,PhysicalMemoryArea>;using PhysHandle=PhysMap::iterator;
 std::shared_mutex mutex;std::mutex unmap_mutex;PhysMap dmem_map;u64 total_direct_size{};Backing impl;
 PhysHandle FindDmemArea(PAddr p){return std::prev(dmem_map.upper_bound(p));}
 PAddr Allocate(PAddr,PAddr,u64,u64,s32);
 s32 DirectQueryAvailable(PAddr,PAddr,u64,PAddr*,u64*);
 PhysHandle CarvePhysArea(PhysMap&,PAddr,u64);
 PhysHandle MergeAdjacent(PhysMap&,PhysHandle);
 PhysHandle Split(PhysMap&,PhysHandle,u64);
 void area(PAddr p,u64 n,PhysicalMemoryType type=PhysicalMemoryType::Free){dmem_map.emplace(p,PhysicalMemoryArea{p,n,0,type});}
 auto snapshot()const {std::vector<std::tuple<PAddr,u64,s32,PhysicalMemoryType>> r;for(auto&[p,a]:dmem_map)r.emplace_back(p,a.size,a.memory_type,a.dma_type);return r;}
};
'''
MAIN=r'''
static constexpr auto FREE=PhysicalMemoryType::Free;
static constexpr auto USED=PhysicalMemoryType::Allocated;
static constexpr PAddr FAIL=std::numeric_limits<PAddr>::max();
static void query(MemoryManager&m,u64 start,u64 end,u64 align,u64 wantBase,u64 wantSize){
 auto before=m.snapshot();PAddr p=123;u64 n=456;
 require(m.DirectQueryAvailable(start,end,align,&p,&n)==0,"query return");
 require(p==wantBase&&n==wantSize,"query exact bounded result");
 require(m.snapshot()==before,"query cannot mutate allocator");
}
static void allocation_cases(){
 MemoryManager m;m.total_direct_size=0x50000;m.area(0,0x10000,USED);m.area(0x10000,0x40000);
 auto before=m.snapshot();
 require(m.Allocate(0,0x10000,0x4000,0x4000,3)==FAIL,"cannot escape searchEnd");
 require(m.snapshot()==before&&m.impl.created.empty(),"failed allocation has no side effects");
 require(m.Allocate(0x10000,0x14000,0x4000,0,3)==0x10000,"exact end fit/default16KiB");
 require(m.impl.created==std::vector<std::pair<PAddr,u64>>{{0x10000,0x4000}},"DMA backing only exact admitted span");
 require(m.Allocate(0,0x50000,0x4000,0xc000,0)==0x18000,"non-power-of-two alignment remains supported");
 require(m.impl.created.size()==1,"onion allocation does not create garlic backing");
 require(m.dmem_map.at(0x18000).memory_type==0&&m.dmem_map.at(0x18000).dma_type==USED,"carve preserves metadata");
 before=m.snapshot();
 for(auto request:std::vector<std::pair<u64,u64>>{{0x50000,0x60000},{0x60000,0x50000},{0,0},{0x10000,0x10000}})
  require(m.Allocate(request.first,request.second,0x4000,0x4000,3)==FAIL,"empty/reversed/outside bounds");
 require(m.Allocate(0,FAIL,FAIL,0x4000,3)==FAIL,"size overflow cannot wrap");
 require(m.Allocate(1,0x50000,0x4000,FAIL,3)==FAIL,"alignment overflow cannot wrap");
 require(m.Allocate(0,0x50000,0,0,3)==FAIL,"zero allocation cannot carve");
 require(m.snapshot()==before&&m.impl.created.size()==1,"failed request transaction");
 MemoryManager empty;empty.total_direct_size=0x10000;
 require(empty.Allocate(0,0x10000,0x4000,0,3)==FAIL,"empty map is safe");
 MemoryManager near;near.total_direct_size=FAIL;near.area(FAIL-0x3ffff,0x3ffff);
 require(near.Allocate(FAIL-0x1000,FAIL,0x4000,0x4000,3)==FAIL,"near-max alignment cannot wrap");
 require(near.Allocate(FAIL-0x3ffff,FAIL,0x4000,0x4000,3)==FAIL-0x3ffff,"near-max legal fit");
}
static void query_cases(){
 MemoryManager m;m.total_direct_size=0x40000;m.area(0,0x40000);
 query(m,0x14000,0x34000,0x10000,0x20000,0x14000);
 query(m,0x14000,0x34000,0,0x14000,0x20000);
 query(m,0,FAIL,0x10000,0,0x40000);
 query(m,0x3c000,0x40000,0x10000,0,0);
 query(m,1,0x40000,FAIL,0,0);
 query(m,0x40000,FAIL,0,0,0);query(m,0x20000,0x10000,0,0,0);
 require(m.DirectQueryAvailable(0,0x40000,0,nullptr,nullptr)==ORBIS_KERNEL_ERROR_EINVAL,"invalid outputs rejected");
 MemoryManager fragmented;fragmented.total_direct_size=0x70000;
 fragmented.area(0,0x20000);fragmented.area(0x20000,0x10000,USED);fragmented.area(0x30000,0x20000);fragmented.area(0x50000,0x20000,USED);
 query(fragmented,0,0x70000,0x4000,0,0x20000);
 query(fragmented,0x4000,0x70000,0x4000,0x30000,0x20000);
 query(fragmented,0x4000,0x40000,0x4000,0x4000,0x1c000);
 require(fragmented.Allocate(0,0x70000,0x4000,0,0)==0,"allocation remains first-fit, not largest-fit");
 MemoryManager near;near.total_direct_size=FAIL;near.area(FAIL-0x3ffff,0x3ffff);
 query(near,FAIL-0x1000,FAIL,0x4000,0,0);
 query(near,FAIL-0x3ffff,FAIL,0x4000,FAIL-0x3ffff,0x3ffff);
}
static void independent_small_oracle(){
 // Enumerate candidate aligned physical addresses in16KiB units; independent
 // of production clipping/subtraction, and exercise real carve+merge each time.
 constexpr u64 unit=0x4000,total=16*unit;
 for(u64 start=0;start<=16;start++)for(u64 end=start;end<=16;end++)for(u64 step:{1,2,3,4}){
  MemoryManager m;m.total_direct_size=total;m.area(0,4*unit);m.area(4*unit,2*unit,USED);m.area(6*unit,5*unit);m.area(11*unit,unit,USED);m.area(12*unit,4*unit);
  u64 best=0,bestN=0,first=FAIL;
  for(u64 x=start;x<end;x++)if(x%step==0){
   u64 n=0;for(u64 y=x;y<end;y++){bool free=(y<4)||(y>=6&&y<11)||(y>=12);if(!free)break;n++;}
   if(n>bestN){best=x*unit;bestN=n;}
   if(n>=2&&first==FAIL)first=x*unit;
  }
  query(m,start*unit,end*unit,step*unit,best,bestN*unit);
  require(m.Allocate(start*unit,end*unit,2*unit,step*unit,0)==first,"first-fit oracle");
 }
}
int main(){try{allocation_cases();query_cases();independent_small_oracle();std::cout<<"DMEM_RANGE_EXECUTION_PASS: bounds, overflow, arbitrary alignments, fit policy, transactional failures, backing spans\n";}catch(const std::exception&e){std::cerr<<e.what()<<"\n";return 1;}}
'''

class DmemRangeExecution(unittest.TestCase):
    def test_production_dmem_ranges(self):
        source=Path(os.environ.get('LSX4_DMEM_SOURCE',ROOT/'funnel-arm/src/core/memory.cpp')).read_text()
        header=(ROOT/'funnel-arm/src/core/memory.h').read_text()
        alignment=(ROOT/'funnel-arm/src/common/alignment.h').read_text()
        code=PRE+'\n'+alignment+'\n'+extract(header,'enum class PhysicalMemoryType')+';\n'+extract(header,'struct PhysicalMemoryArea')+';\n'+CLASS
        for signature in ['PAddr MemoryManager::Allocate(', 's32 MemoryManager::DirectQueryAvailable(',
                          'MemoryManager::PhysHandle MemoryManager::MergeAdjacent(',
                          'MemoryManager::PhysHandle MemoryManager::CarvePhysArea(',
                          'MemoryManager::PhysHandle MemoryManager::Split(']:
            code+='\n'+extract(source,signature)
        with tempfile.TemporaryDirectory(prefix='lsx4-dmem-range-') as td:
            folder=Path(td);cpp=folder/'probe.cpp';exe=folder/'probe.exe';cpp.write_text(code+'\n'+MAIN)
            compiler,env,msvc=compiler_command()
            cmd=compiler+[str(cpp)]+([f'/Fe:{exe}',f'/Fo:{folder}/'] if msvc else ['-o',str(exe)])
            result=subprocess.run(cmd,capture_output=True,text=True,env=env,cwd=folder)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            result=subprocess.run([str(exe)],capture_output=True,text=True,env=env,timeout=20)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            self.assertIn('DMEM_RANGE_EXECUTION_PASS',result.stdout)

if __name__=='__main__': unittest.main()
