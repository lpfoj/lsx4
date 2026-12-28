"""Execute the production CMC semantic/native paths and flag-flow contract."""
from pathlib import Path
import re
import unittest
from tests import test_exact_snapshot_retry_execution as execution

CORE=Path(__file__).resolve().parents[1]/'src/executor/dynamic_translation/retiring_execution_core.cpp'


class Ps5Cmc(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_complement_only_cf_including_lazy_flags(self):
        text=CORE.read_text(encoding='utf-8')
        native=execution.block(text,'case X86_MNEMONIC_CMC: {')
        native=native[native.index('{')+1:-1].replace('break;','')
        semantic=text[text.rfind('case X86_MNEMONIC_CMC:'):].split('#endif',1)[0]
        semantic=semantic.split(':',1)[1]
        flow=re.search(r'case X86_MNEMONIC_CMC:\s*(flow.use.*?)return flow;',text,re.S).group(1)
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
namespace Lsx4::Translation { constexpr uint64_t CarryFlag=1; }
constexpr uint64_t kFlagCf=1;
struct State { uint64_t rflags{},pendingFlags{}; bool deferred{}; };
void MaterializeDeferredFlags(State&s){if(s.deferred){s.rflags=s.pendingFlags;s.deferred=false;}}
uint64_t semantic(State*state){''' + semantic + r'''}
struct Reg {unsigned i;};
struct Code { std::array<uint64_t,16> regs{};Reg x10{10},x11{11};
 void mov(Reg r,uint64_t v){regs[r.i]=v;}
 void eor(Reg d,Reg a,Reg b){regs[d.i]=regs[a.i]^regs[b.i];}
};
void native(State&s){Code c;auto*code=&c;
 auto emit_materialize_deferred_flags=[&](bool){MaterializeDeferredFlags(s);};
 auto load_guest_rflags=[&](Reg r){c.regs[r.i]=s.rflags;};
 auto store_guest_rflags=[&](Reg r){s.rflags=c.regs[r.i];};
''' + native + r'''}
struct Flow {uint64_t use{},def{};bool known{};};
Flow flagFlow(){Flow flow;''' + flow + r'''return flow;}
int main(){
 auto f=flagFlow();assert(f.known&&f.use==1&&f.def==1);
 for(uint64_t bits=0;bits<65536;++bits)for(bool deferred:{false,true}){
  uint64_t value=bits|0xface0000d0000000ULL;State a{value^1,value,deferred};
  if(!deferred)a.rflags=value;auto b=a;
  assert(semantic(&a)==0);native(b);
  assert(a.rflags==(value^1)&&b.rflags==a.rflags&&!a.deferred&&!b.deferred);
  assert(semantic(&a)==0);native(b);assert(a.rflags==value&&b.rflags==value);
 }
}
''')

    def test_all_cmc_routes_are_ps5_guarded_and_cf_is_read(self):
        text=CORE.read_text(encoding='utf-8')
        positions=[m.start() for m in re.finditer('case X86_MNEMONIC_CMC:',text)]
        self.assertEqual(len(positions),6)
        for at in positions:
            self.assertGreater(text.rfind('#if defined(LSX4_PS5_DESKTOP_PATH)',0,at),
                               text.rfind('#endif',0,at))
        self.assertRegex(text,r'case X86_MNEMONIC_CMC:\s*#endif\s*return Lsx4::Translation::CarryFlag;')


if __name__=='__main__':
    unittest.main()
