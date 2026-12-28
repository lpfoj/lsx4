"""Execute production PS5 native AGC patches and atomic register-table decoding."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5NativeAgcIndirect(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_current_indexed_register_packets_snapshot_and_index_type(self):
        header = (ROOT / 'src/executor/ps5_desktop/agc_indirect_packet.h').as_posix()
        self.execute('#include "' + header + '"\n' + r'''
#include <cassert>
#include <cstring>
#include <map>
using namespace Lsx4::Ps5Desktop;
int main(){
 std::map<uint32_t,uint32_t> registers{{0x243,0},{9,123}};
 std::array<uint32_t,3> words{0xc0017a00,0x20000243,0x441};
 unsigned reads=0;bool readable=true;
 auto read=[&](uint64_t a,void* p,size_t n){++reads;if(!readable||a!=0x1004||n!=8)return false;
  std::memcpy(p,words.data()+1,n);return true;};
 assert(NativeAgcIndexedRegisterClass(0x7a)==AgcIndirectClass::Uconfig);
 assert(NativeAgcIndexedRegisterClass(0x79)==AgcIndirectClass::Invalid);
 assert(ApplyNativeAgcIndexedRegisters(0x1000,3,read,registers));
 assert(registers.at(0x243)==0x441&&(registers.at(0x243)&3)==1&&registers.at(9)==123);
 const auto before=registers;readable=false;
 assert(!ApplyNativeAgcIndexedRegisters(0x1000,3,read,registers)&&registers==before);
 readable=true;words[1]=0x20010000;
 assert(!ApplyNativeAgcIndexedRegisters(0x1000,3,read,registers)&&registers==before);
 auto n=reads;
 assert(!ApplyNativeAgcIndexedRegisters(UINT64_MAX-8,3,read,registers)&&reads==n);
 assert(!ApplyNativeAgcIndexedRegisters(0x1000,2,read,registers)&&reads==n);
 assert(!ApplyNativeAgcIndexedRegisters(0x1000,0x4002,read,registers)&&reads==n);
}
''')
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        consumer = execution.block(source, 'if (Lsx4::Ps5Desktop::NativeAgcIndexedRegisterClass(opcode) ==')
        self.assertIn('ApplyNativeAgcIndexedRegisters(', consumer)
        self.assertIn('uc_registers.find(0x243u)', consumer)
        self.assertIn('index_size = found->second & 3u', consumer)

    def test_index_size_constructor_matches_current_decoder_without_changing_legacy(self):
        header = (ROOT / 'src/executor/ps5_desktop/agc_indirect_packet.h').as_posix()
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        constructor = execution.block(source, 'bool TryAgcSetIndexSize(')
        self.execute('#include "' + header + '"\n' + r'''
#include <atomic>
#include <cassert>
#include <cstring>
namespace Lsx4::Translation {struct HleBridgeRequest{std::array<uint64_t,6> integer_arguments{};};}
struct {std::atomic<bool> scoped_imports=false;}g_runtime;
constexpr unsigned AgcItIndexType=0x2a;
unsigned words_reserved=0;bool writable=true;
std::array<uint32_t,3> packet{};
bool TryAllocateAgcCommandDwords(uint64_t a,unsigned n,uint64_t& out){words_reserved=n;out=0x1000;return a!=0;}
bool TryWriteGuestBytes(uint64_t a,const void* p,size_t n){if(!writable||a!=0x1000)return false;
 packet={};std::memcpy(packet.data(),p,n);return true;}
uint32_t AgcPm4(unsigned n,unsigned op,unsigned){return 0xc0000000u|((n-2)<<16)|(op<<8);}
''' + constructor + r'''
int main(){
 Lsx4::Translation::HleBridgeRequest r;r.integer_arguments={1,1,0,0,0,0};uint64_t result;
 assert(TryAgcSetIndexSize(r,result)&&result==0x1000&&words_reserved==2&&packet[0]==0xc0002a00);
 r.integer_arguments[2]=1;assert(TryAgcSetIndexSize(r,result)&&result==0&&words_reserved==2);
 g_runtime.scoped_imports=true;
 for(unsigned size=0;size<4;++size)for(unsigned policy=0;policy<4;++policy){
  r.integer_arguments[1]=size;r.integer_arguments[2]=policy;
  assert(TryAgcSetIndexSize(r,result)&&result==0x1000&&words_reserved==3);
  assert(packet[0]==0xc0017a00&&packet[1]==0x20000243);
  assert(packet[2]==(0x400u|size|(policy<<6)));
 }
 writable=false;assert(TryAgcSetIndexSize(r,result)&&result==0);
}
''')

    def preamble(self):
        return '#include "' + (ROOT / 'src/executor/ps5_desktop/agc_indirect_packet.h').as_posix() + '"\n' + r'''
#include <cassert>
#include <cstring>
#include <string_view>
#include <vector>
#include <map>
namespace Lsx4::Translation {struct HleBridgeRequest {std::array<uint64_t,6> integer_arguments{};};}
using Request=Lsx4::Translation::HleBridgeRequest;
constexpr uint32_t MemoryFault=0x80020101, AgcItNop=0x10;
constexpr uint32_t AgcRCxRegsIndirect=0x12,AgcRShRegsIndirect=0x11,AgcRUcRegsIndirect=0x13;
uint64_t OrbisError(uint32_t e){return uint64_t(int64_t(int32_t(e)));}
std::array<uint8_t,64> memory;
std::array<std::array<uint32_t,2>,3> table{{{1,111},{2,222},{3,333}}};
bool readable=true,writable=true,table_readable=true;unsigned writes=0;
size_t capacity=20;
bool TryReadGuestBytes(uint64_t a,void* p,size_t n){
 if(!readable)return false;
 if(a==0x8000&&n==24){if(!table_readable)return false;std::memcpy(p,table.data(),n);return true;}
 if(a<0x1000||a>0x1000+capacity||n>capacity-(a-0x1000))return false;
 std::memcpy(p,memory.data()+8+(a-0x1000),n);return true;
}
bool TryWriteGuestBytes(uint64_t a,const void* p,size_t n){
 if(!writable||a<0x1000||a>0x1000+capacity||n>capacity-(a-0x1000))return false;
 ++writes;std::memcpy(memory.data()+8+(a-0x1000),p,n);return true;
}
template<class T>bool TryReadGuestValue(uint64_t a,T& value){return TryReadGuestBytes(a,&value,sizeof(value));}
template<class T>bool TryWriteGuestValue(uint64_t a,T value){return TryWriteGuestBytes(a,&value,sizeof(value));}
void Load(std::array<uint32_t,5> p){memory.fill(0xa5);std::memcpy(memory.data()+8,p.data(),20);}
std::array<uint32_t,5> Packet(){std::array<uint32_t,5> p;std::memcpy(p.data(),memory.data()+8,20);return p;}
uint32_t Header(uint32_t op){return 0xc0030000|(op<<8);}
'''

    def test_native_patches_preserve_flags_and_reject_wrong_or_truncated_packets(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        functions = execution.block(source, 'bool TryAgcPatchIndirectAddress(')
        functions += execution.block(source, 'bool TryAgcPatchIndirectCount(')
        branch = execution.block(source, 'if (symbol == "whb1RL7K4Ss" ||')
        self.execute(self.preamble() + functions + r'''
bool Set(std::string_view symbol,const Request& request,uint64_t& result){
''' + branch + r'''
 return false;
}
int main(){
 Request r;r.integer_arguments={0x1000,0x1234567800008003ULL,0,0,0,0};uint64_t result;
 for(uint32_t op:{0x9fu,0x63u,0x64u}){
  std::array<uint32_t,5> p{Header(op),0x8001,0,0x80000000,0xa0003fff};Load(p);
  assert(TryAgcPatchIndirectAddress(r,op,result)&&result==0);
  auto a=Packet();assert(a[1]==0x8001&&a[2]==0x12345678&&a[3]==p[3]&&a[4]==p[4]);
  r.integer_arguments[1]=2;assert(TryAgcPatchIndirectCount(r,op,result)&&result==0);
  a=Packet();assert(a[4]==0xa0000001&&a[1]==0x8001&&a[2]==0x12345678);
  auto symbol=op==0x9f?"whb1RL7K4Ss":op==0x63?"nCUgItdN2ms":"fRG-JOH5+sI";
  r.integer_arguments[1]=0x10003;assert(Set(symbol,r,result)&&result==0);
  assert(Packet()[4]==0xa0000003);
  auto before=memory;auto n=writes;
  assert(TryAgcPatchIndirectAddress(r,op==0x9f?0x63:0x9f,result)&&result==OrbisError(0x8a6c000c));
  assert(memory==before&&writes==n);
  assert(TryAgcPatchIndirectCount(r,op==0x9f?0x63:0x9f,result)&&result==OrbisError(0x8a6c000c));
  assert(memory==before&&writes==n);
  for(size_t i=0;i<64;++i)if(i<8||i>=28)assert(memory[i]==0xa5);
  for(uint32_t bad:{Header(op)-0x10000,Header(op)+0x10000,Header(op)&0x3fffffff}){
   p[0]=bad;Load(p);before=memory;n=writes;
   assert(TryAgcPatchIndirectAddress(r,op,result)&&result==OrbisError(0x8a6c000c));
   assert(TryAgcPatchIndirectCount(r,op,result)&&result==OrbisError(0x8a6c000c));
   assert(Set(symbol,r,result)&&result==OrbisError(0x8a6c000c));
   assert(memory==before&&writes==n);
  }
  p[0]=Header(op);Load(p);before=memory;capacity=16;n=writes;
  assert(TryAgcPatchIndirectAddress(r,op,result)&&result==OrbisError(MemoryFault));
  assert(TryAgcPatchIndirectCount(r,op,result)&&result==OrbisError(MemoryFault));
  assert(Set(symbol,r,result)&&result==OrbisError(MemoryFault));
  assert(memory==before&&writes==n);capacity=20;
  writable=false;assert(TryAgcPatchIndirectCount(r,op,result)&&result==OrbisError(MemoryFault));writable=true;
  r.integer_arguments[1]=0x1234567800008003ULL;
 }
 // Retain the valid legacy wrapper layout and its existing unmasked add behavior.
 Load({0xc0020000|(AgcItNop<<8)|(AgcRCxRegsIndirect<<2),7,0x8000,0,0});
 r.integer_arguments[1]=2;assert(TryAgcPatchIndirectCount(r,0x9f,result)&&result==0&&Packet()[1]==9);
 assert(Set("whb1RL7K4Ss",r,result)&&result==0&&Packet()[1]==2);
 r.integer_arguments[1]=0x1234567800009000ULL;
 assert(TryAgcPatchIndirectAddress(r,0x9f,result)&&result==0);
 assert(Packet()[2]==0x9000&&Packet()[3]==0x12345678);
 readable=false;auto before=memory;auto n=writes;
 assert(TryAgcPatchIndirectAddress(r,0x9f,result)&&result==OrbisError(MemoryFault));
 assert(TryAgcPatchIndirectCount(r,0x9f,result)&&result==OrbisError(MemoryFault));
 assert(memory==before&&writes==n);
}
''')

    def test_decoder_snapshots_whole_table_before_register_publication(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        branch = execution.block(source, 'if (opcode == 0x9fu || opcode == 0x63u || opcode == 0x64u) {\n            std::array')
        self.execute(self.preamble() + r'''
std::map<uint32_t,uint32_t> cx_registers,sh_registers,uc_registers;
template<class Registers,class Pairs,class Words>
void TraceNativeAgcState(uint64_t,uint32_t,const Registers&,const Pairs&,const Words&){}
struct {unsigned failures=0;void Fail(unsigned line,uint64_t at){assert(line>0&&at==0x40);++failures;}} submit_trace;
bool Decode(uint32_t opcode,size_t length,uint64_t& result){uint64_t packet_address=0x1000,offset=0x40;uint32_t header=Header(opcode);
''' + branch + r'''
 result=0;return true;
}
int main(){uint64_t result;
 for(uint32_t op:{0x9fu,0x63u,0x64u}){
  table={{{1,111},{2,222},{3,333}}};
  cx_registers.clear();sh_registers.clear();uc_registers.clear();
  Load({Header(op),0x8003,0,0x80000000,0xc0000003});
  auto failures=submit_trace.failures;
  assert(Decode(op,5,result)&&result==0&&submit_trace.failures==failures);
  auto& target=op==0x9f?cx_registers:op==0x63?sh_registers:uc_registers;
  assert(target.size()==3&&target[1]==111&&target[2]==222&&target[3]==333);
  assert(cx_registers.size()+sh_registers.size()+uc_registers.size()==3);
  auto before=target;table_readable=false;
  assert(Decode(op,5,result)&&result==OrbisError(MemoryFault)&&target==before);
  table_readable=true;
  assert(Decode(op,4,result)&&result==OrbisError(0x8a6c000c)&&target==before);
  capacity=16;assert(Decode(op,5,result)&&result==OrbisError(MemoryFault)&&target==before);capacity=20;
  Load({Header(op),0xfffffffc,0xffffffff,0x80000000,3});
  assert(Decode(op,5,result)&&result==OrbisError(MemoryFault)&&target==before);
  assert(submit_trace.failures==failures+4);
  Load({Header(op),0,0,0x80000000,0});
  assert(Decode(op,5,result)&&result==0&&target==before);
  target.clear();table={{{0x70000001,111},{0xffffffff,222},
                        {op==0x63?0x280u:op==0x64?0xa2u:3u,333}}};
  Load({Header(op),0x8000,0,0x80000000,3});
  assert(Decode(op,5,result)&&result==0);
  assert(target[1]==111&&!target.contains(0x70000001)&&!target.contains(0xffffffff));
  assert(target.size()==(op==0x9f?2:1));
 }
}
''')

    def test_production_constructor_roundtrip_and_allocator_extent(self):
        source = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        function = execution.block(source, 'bool TryAgcSetRegistersIndirect(')
        size_branch = execution.block(source, 'if (symbol == "nNlUtdDDvZ0")')
        self.execute(self.preamble() + r'''
bool allocation_ok=true;uint32_t allocated=0;
bool TryAllocateAgcCommandDwords(uint64_t buffer,uint32_t n,uint64_t& out){
 allocated=n;if(!allocation_ok||buffer!=0x3000)return false;out=0x1000;return true;
}
''' + function + r'''
bool Size(std::string_view symbol,uint64_t& result){
''' + size_branch + r'''
 return false;
}
int main(){Request r;uint64_t result;r.integer_arguments={0x3000,0x8003,3,0,0,0};
 for(auto pair:{std::pair{AgcRCxRegsIndirect,Lsx4::Ps5Desktop::AgcIndirectClass::Context},
                std::pair{AgcRShRegsIndirect,Lsx4::Ps5Desktop::AgcIndirectClass::Shader},
                std::pair{AgcRUcRegsIndirect,Lsx4::Ps5Desktop::AgcIndirectClass::Uconfig}}){
  memory.fill(0xa5);
  assert(TryAgcSetRegistersIndirect(r,pair.first,result)&&result==0x1000&&allocated==5);
  auto packet=Packet();auto decoded=Lsx4::Ps5Desktop::DecodeNativeAgcIndirect(packet);
  assert(decoded.kind==pair.second&&decoded.address==0x8000&&decoded.count==3);
  assert(packet[3]==0x80000000);
  for(size_t i=0;i<memory.size();++i)if(i<8||i>=28)assert(memory[i]==0xa5);
 }
 assert(Size("nNlUtdDDvZ0",result)&&result==20);
 auto before=memory;auto n=writes;allocation_ok=false;
 assert(TryAgcSetRegistersIndirect(r,AgcRCxRegsIndirect,result)&&result==0);
 assert(memory==before&&writes==n);allocation_ok=true;capacity=16;
 assert(TryAgcSetRegistersIndirect(r,AgcRCxRegsIndirect,result)&&result==0);
 assert(memory==before&&writes==n);
 auto packet=Lsx4::Ps5Desktop::MakeNativeAgcIndirect(Lsx4::Ps5Desktop::AgcIndirectClass::Shader,
    0x1234567800008003ULL,0xffff);
 auto decoded=Lsx4::Ps5Desktop::DecodeNativeAgcIndirect(packet);
 assert(decoded.address==0x1234567800008000ULL&&decoded.count==0x3fff);
}
''')


if __name__ == '__main__':
    unittest.main()
