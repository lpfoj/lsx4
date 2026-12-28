"""Execute native ContextState command ABI and push/pop lifetime, not a filler."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
ROOT = Path(__file__).resolve().parents[1]
HEADER = (ROOT/'src/executor/ps5_desktop/agc_context_state.h').as_posix()
class NativeContextState(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute
    def test_wire_layout_all_operations(self):
        self.execute('#include "'+HEADER+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 std::array<uint32_t,32> words{};uint32_t n=99;
 for(unsigned op=0;op<4;op++){
  assert(BuildNativeAgcContextState(op,words,n));
  assert(n==(op==0?5u:op==3?32u:27u));
  assert(words[0]==(op==2?0xc0011068u:0xc0031068u)&&words[1]==op);
  unsigned cursor=0,packets=0;
  while(cursor<n){unsigned length=((words[cursor]>>16)&0x3fff)+2;
   assert((words[cursor]&0xffff)==(cursor==0?0x1068u:0x1000u));
   for(unsigned i=cursor+2;i<cursor+length;i++)assert(words[i]==0);
   if(cursor)assert(words[cursor+1]==0);cursor+=length;packets++;
  }
  assert(cursor==n&&packets==(op==0?1u:op==3?6u:5u));
 }
 auto previous=words;unsigned old=n;
 assert(!BuildNativeAgcContextState(4,words,n)&&words==previous&&n==old);
 assert(!BuildNativeAgcContextState(0x100000001ULL,words,n));
}
''')
    def test_context_restoration_is_exact_and_fail_closed(self):
        self.execute('#include "'+HEADER+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 NativeAgcContext context;SeedNativeAgcContext(context,true);
 context[0x202]=0xcc0010;context[0x318]=0xabcdef;
 const auto original=context;std::optional<NativeAgcContext> saved;
 std::array<uint32_t,3> push{0xc0011068,1,0},pop{0xc0011068,2,0};
 assert(!ApplyNativeAgcContextState(pop,context,saved,true)&&context==original&&!saved);
 assert(!ApplyNativeAgcContextState(push,context,saved,false)&&context==original&&!saved);
 assert(ApplyNativeAgcContextState(push,context,saved,true)&&*saved==original);
 context[0x202]=0xcc0000;context[0x318]=0x123456;
 auto metadata=context;
 assert(!ApplyNativeAgcContextState(push,context,saved,true)&&context==metadata&&*saved==original);
 auto bad=pop;bad[2]=1;
 assert(!ApplyNativeAgcContextState(bad,context,saved,true)&&context==metadata&&*saved==original);
 assert(ApplyNativeAgcContextState(pop,context,saved,true)&&context==original&&!saved);
 std::array<uint32_t,5> push_clear{0xc0031068,3,0,0,0};
 assert(ApplyNativeAgcContextState(push_clear,context,saved,true)&&*saved==original);
 assert(context.at(0x202)==0xcc0010&&context.at(0x318)==0);
 context[0x202]=0xcc0060;assert(ApplyNativeAgcContextState(pop,context,saved,true)&&context==original);
 std::array<uint32_t,5> clear{0xc0031068,0,0,0,0};
 assert(ApplyNativeAgcContextState(clear,context,saved,true)&&context.at(0x318)==0);
 clear[1]=4;assert(!ApplyNativeAgcContextState(clear,context,saved,true));
 clear[1]=0;clear[0]|=1;assert(!ApplyNativeAgcContextState(clear,context,saved,true));
}
''')
    def test_real_constructor_and_native_consumer(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        function=execution.block(source,'bool TryAgcNativeContextState(')
        self.execute('#include "'+HEADER+'"\n'+r'''
#include <cassert>
#include <cstring>
namespace Lsx4::Translation{struct HleBridgeRequest{std::array<uint64_t,6> integer_arguments{};};}
std::array<uint32_t,32> captured{};unsigned allocated=0,bytes=0;bool writable=true;
bool TryAllocateAgcCommandDwords(uint64_t buf,uint32_t n,uint64_t&out){allocated=n;out=0x1000;return buf!=0;}
bool TryWriteGuestBytes(uint64_t addr,const void*src,size_t n){if(!writable)return false;assert(addr==0x1000);bytes=n;std::memcpy(captured.data(),src,n);return true;}
'''+function+r'''
int main(){
 Lsx4::Translation::HleBridgeRequest r;uint64_t result;
 for(unsigned op=0;op<4;op++){
  r.integer_arguments={1,op,0,0,0,0};assert(TryAgcNativeContextState(r,result)&&result==0x1000);
  assert(bytes==allocated*4&&captured[1]==op&&allocated==(op==0?5u:op==3?32u:27u));
 }
 r.integer_arguments[1]=4;assert(TryAgcNativeContextState(r,result)&&result==0);
 r.integer_arguments={0,1,0,0,0,0};assert(TryAgcNativeContextState(r,result)&&result==0);
 r.integer_arguments={1,2,0,0,0,0};writable=false;assert(TryAgcNativeContextState(r,result)&&result==0);
}
''')
        self.assertIn('if (UseFullGen5Graphics()) return TryAgcNativeContextState(request, result);',source)
        self.assertIn('return TryAgcType2Packet(request, result);',source)
        self.assertIn('native_queue && opcode == AgcItNop && packet_register == 0x1au',source)
        self.assertIn('cx_registers, saved_context, queue == 0',source)
        self.assertIn('saved_context = state.saved_context;',source)
        self.assertIn('state.saved_context = saved_context;',source)
if __name__=='__main__':unittest.main()
