from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support
from tests import test_ps5_native_queue_state_execution as queues
from tests import test_ps5_native_context_state_execution as contexts

ROOT = Path(__file__).resolve().parents[1]
FLAGS = '#define LSX4_PS5_DESKTOP_PATH 1\n#define LSX4_PS5_COMPACT_AGC_REGISTERS 1\n'

class RegisterBank(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_differential_presence_zero_reset_copy_iteration_and_unknown_offsets(self):
        self.execute(FLAGS + '#include "' +
            (ROOT/'src/executor/ps5_desktop/gen5_register_bank.h').as_posix() + '"\n' + r'''
#include <cassert>
#include <vector>
#include <unordered_map>
using namespace Lsx4::Ps5Desktop;
int main(){
 Gen5RegisterBank b; std::unordered_map<uint32_t,uint32_t> reference;
 uint32_t rng=0x12345678; auto random=[&]{rng^=rng<<13;rng^=rng>>17;rng^=rng<<5;return rng;};
 for(unsigned step=0;step<30000;++step){
  const auto key=(step%9)?random()%1024:random(); const auto value=random();
  switch(step%7){
  case 0:b[key]=value;reference[key]=value;break;
  case 1:{auto a=b.emplace(key,value);auto c=reference.emplace(key,value);assert(a.second==c.second&&a.first->second==c.first->second);break;}
  case 2:assert(b.erase(key)==reference.erase(key));break;
  case 3:{auto it=b.find(key);auto at=reference.find(key);assert((it==b.end())==(at==reference.end()));if(at!=reference.end())assert(it->first==key&&it->second==at->second);break;}
  case 4:if(step%101==0){b.clear();reference.clear();}break;
  case 5:{auto copy=b;assert(copy==b);copy[key]=0;assert(copy.contains(key));assert(b.contains(key)==reference.contains(key));break;}
  case 6:{const auto& c=b;assert(c.contains(key)==reference.contains(key));if(reference.contains(key))assert(c.at(key)==reference.at(key));break;}
  }
  assert(b.size()==reference.size()&&b.empty()==reference.empty());
  if(step%97==0){
   const auto& c=b; std::vector<Gen5RegisterBank::value_type> snapshot(c.begin(),c.end());
   assert(snapshot.size()==reference.size());std::unordered_map<uint32_t,uint32_t> seen;
   for(const auto& [k,v]:snapshot){assert(reference.contains(k)&&reference.at(k)==v);assert(seen.emplace(k,v).second);}
  }
 }
 b.clear();b[0]=7;b[1023]=0;b[1024]=9;b[UINT32_MAX]=11;
 assert(b.size()==4&&b.at(1023)==0&&!b.contains(1022));
 b.clear();assert(b.empty()&&!b.contains(0)&&!b.contains(1023)&&!b.contains(UINT32_MAX));
 assert(b[0]==0);bool threw=false;try{b.at(1);}catch(const std::out_of_range&){threw=true;}assert(threw);
 Gen5RegisterBank c{{3,7},{4,0},{3,99},{5000,1}};assert(c.size()==3&&c.at(3)==7&&c.at(4)==0);
}
''')

    def test_dense_reads_writes_and_copies_do_not_allocate(self):
        self.execute(FLAGS + '#include "' +
            (ROOT/'src/executor/ps5_desktop/gen5_register_bank.h').as_posix() + '"\n' + r'''
#include <cassert>
#include <cstdlib>
#include <new>
static size_t allocations;
void* operator new(size_t size){++allocations;if(auto p=std::malloc(size?size:1))return p;throw std::bad_alloc();}
void operator delete(void* p) noexcept{std::free(p);}
void operator delete(void* p,size_t) noexcept{std::free(p);}
int main(){using namespace Lsx4::Ps5Desktop;const auto before=allocations;
 Gen5RegisterBank bank;for(uint32_t k=0;k<1024;++k)bank[k]=k;
 for(unsigned n=0;n<500;++n){auto copy=bank;copy[n]=n+7;assert(copy.at(n)==n+7&&bank.at(n)==n);copy.clear();copy[n]=0;assert(copy.contains(n));}
 assert(allocations==before);
}
''')

class CompactQueueState(queues.NativeQueueState):
    def execute(self, source):
        support.ExactSnapshotRetry.execute(self, FLAGS + source)

class CompactContextState(contexts.NativeContextState):
    def execute(self, source):
        support.ExactSnapshotRetry.execute(self, FLAGS + source)

if __name__ == '__main__':
    unittest.main()
