"""Execute the real snapshot plan walk against nested physical alias layouts."""
import os,subprocess,tempfile,unittest
from pathlib import Path
from tests.test_pthread_cond_deadline_execution import compiler_command
ROOT=Path(__file__).resolve().parents[1]
SOURCE=Path(os.environ.get('LSX4_SNAPSHOT_ALIAS_SOURCE',ROOT/'funnel-arm/src/core/memory.cpp'))
def extract(text,signature):
 a=text.index(signature);p=text.index('{',a);q=p+1;depth=1
 while depth:depth+=(text[q]=='{')-(text[q]=='}');q+=1
 return text[a:q]
PRE=r'''
#include <algorithm>
#include <atomic>
#include <cassert>
#include <cstdint>
#include <iostream>
#include <limits>
#include <map>
#include <mutex>
#include <random>
#include <stdexcept>
#include <utility>
#include <vector>
using u64=std::uint64_t;using VAddr=u64;using PAddr=u64;
#define ASSERT(x) assert(x)
enum class VMAType{Direct,Flexible,Pooled,File,Other,Free};
enum class MemoryProt:unsigned{CpuRead=1,CpuWrite=2};
MemoryProt operator&(MemoryProt a,MemoryProt b){return MemoryProt(unsigned(a)&unsigned(b));}
bool True(MemoryProt p){return unsigned(p)!=0;}
struct Physical{u64 base,size;};
struct VMA{u64 base,size;MemoryProt prot;VMAType type;std::map<u64,Physical>phys_areas;
 bool IsMapped()const{return type!=VMAType::Free;}};
struct MemoryManager{
 using SnapshotRange=std::pair<VAddr,u64>;
 struct SnapshotReadGuard{MemoryManager*owner;};
 struct ReplayRange{u64 base,size;};
 struct WritableAliasRecord{u64 physical_begin,physical_end,virtual_begin;bool cpu_writable;};
 std::map<u64,VMA>vma_map;std::mutex alias_cache_mutex;
 std::atomic<u64>vma_generation{1};u64 alias_cache_generation=0;
 bool writable_alias_cache_valid=true;
 std::vector<WritableAliasRecord>writable_alias_cache;
 std::vector<u64>writable_alias_prefix_max_end;
 bool HasPhysicalBacking(const VMA&v){return v.type==VMAType::Direct||v.type==VMAType::Flexible||v.type==VMAType::Pooled;}
 const ReplayRange* FindReplayRange(u64){return nullptr;}
 auto FindVMA(u64 a){return std::prev(vma_map.upper_bound(a));}
 bool RebuildWritableAliasCacheLocked();
 bool BuildSnapshotWriteRangesUncached(const SnapshotReadGuard&,VAddr,u64,std::vector<SnapshotRange>&,std::vector<SnapshotRange>&);
 void add(u64 va,u64 pa,u64 n,bool write=true){vma_map.emplace(va,VMA{va,n,write?MemoryProt(3):MemoryProt(1),VMAType::Direct,{{0,{pa,n}}}});++vma_generation;}
};
void require(bool ok,const char*why){if(!ok)throw std::runtime_error(why);}
using Ranges=std::vector<MemoryManager::SnapshotRange>;
'''
MAIN=r'''
int main(){try{
 {MemoryManager m;m.add(0x100000,0,0x20000);m.add(0x200000,0x1000,0x1000);m.add(0x300000,0x9000,0x2000,false);
  Ranges w,a;require(m.BuildSnapshotWriteRangesUncached({&m},0x300000,0x1800,w,a),"nested disjoint record rejected valid snapshot");
  require(w==Ranges{{0x109000,0x1800}},"write protection must include exactly the broad writable alias");
  require(a==Ranges{{0x109000,0x1800},{0x300000,0x1800}},"read-only request and writable sibling coverage");
  std::cout<<"PASS nested physical interval with unrelated shorter mapping\n";}
 std::mt19937_64 random(0x20287);unsigned cases=0;
 for(unsigned trial=0;trial<400;++trial){MemoryManager m;m.add(0x10000000,0,0x100000);
  for(unsigned i=0;i<24;++i){u64 begin=random()%0x80000,n=1+random()%0x20000;m.add(0x20000000+u64(i)*0x200000,begin,n,(random()&1)!=0);}
  u64 pa=random()%0x80000,n=1+random()%0x8000,va=0x80000000;m.add(va,pa,n,(trial&1)!=0);
  Ranges w,a,ew,ea;
  // Brute-force oracle ignores the prefix index and considers every physical span.
  for(const auto&[base,v]:m.vma_map)for(const auto&[off,p]:v.phys_areas){
   u64 lo=std::max(pa,p.base),hi=std::min(pa+n,p.base+p.size);if(lo>=hi)continue;
   auto range=std::make_pair(base+off+lo-p.base,hi-lo);ea.push_back(range);if(True(v.prot&MemoryProt::CpuWrite))ew.push_back(range);}
  require(m.BuildSnapshotWriteRangesUncached({&m},va,n,w,a),"valid randomized physical layout rejected");
  require(w==ew&&a==ea,"snapshot plan differs from exhaustive physical intersection oracle");++cases;
 }
 {MemoryManager m;m.add(0x100000,0,0x1000);Ranges w,a;
  require(m.BuildSnapshotWriteRangesUncached({&m},0,0,w,a)&&w.empty()&&a.empty(),"empty snapshot");
  require(!m.BuildSnapshotWriteRangesUncached({&m},~u64(0)-3,8,w,a),"request overflow must fail");
  require(!m.BuildSnapshotWriteRangesUncached({&m},0x200000,4,w,a),"unmapped memory must fail");
  m.vma_map.at(0x100000).type=VMAType::File;++m.vma_generation;
  require(!m.BuildSnapshotWriteRangesUncached({&m},0x100000,4,w,a),"unknown shared file identity must fail");
 }
 {MemoryManager m;m.add(0x100000,0,0x10000);m.add(~u64(0)-15,0x2000,0x1000);Ranges w,a;
  require(!m.BuildSnapshotWriteRangesUncached({&m},0x102100,16,w,a),"overlapping alias address overflow must fail");
 }
 {MemoryManager m;m.add(0x100000,~u64(0)-15,32);Ranges w,a;
  require(!m.BuildSnapshotWriteRangesUncached({&m},0x100000,4,w,a),"invalid physical topology must fail");
 }
 std::cout<<"PASS "<<cases<<" randomized alias plans and invalid-range checks\n";return 0;
}catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 23;}}
'''
class SnapshotAliasIntervalExecution(unittest.TestCase):
 def test_physical_interval_plan(self):
  text=SOURCE.read_text();bodies=[extract(text,s)for s in ['bool MemoryManager::RebuildWritableAliasCacheLocked(', 'bool MemoryManager::BuildSnapshotWriteRangesUncached(']]
  cc,env,msvc=compiler_command()
  with tempfile.TemporaryDirectory(prefix='snapshot-alias-')as tmp:
   d=Path(tmp);src=d/'test.cpp';exe=d/('test.exe'if os.name=='nt'else'test');src.write_text(PRE+'\n'.join(bodies)+MAIN)
   args=cc+[str(src),'/Fe:'+str(exe)]if msvc else cc+[str(src),'-pthread','-o',str(exe)]
   r=subprocess.run(args,cwd=d,env=env,capture_output=True,text=True,timeout=120);self.assertEqual(r.returncode,0,r.stdout+r.stderr)
   r=subprocess.run([str(exe)],cwd=d,capture_output=True,text=True,timeout=20);self.assertEqual(r.returncode,0,r.stdout+r.stderr)
   self.assertIn('PASS 400 randomized',r.stdout)
if __name__=='__main__':unittest.main()
