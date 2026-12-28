"""Execute production byte/word broadcast reads, including exact memory widths."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class SmallBroadcast(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_ps5_broadcast_and_unchanged_ps4_rejection(self):
        core = (ROOT/'src/executor/dynamic_translation/retiring_execution_core.cpp').read_text()
        packed = (ROOT/'src/executor/dynamic_translation/packed_lane_ops.cpp').read_text()
        reader = execution.block(core, 'bool ReadScalarLaneBits(')
        scalar = execution.block(core, 'template <typename Scalar>\nbool ReadScalarLane(')
        broadcast = execution.block(core, 'bool BroadcastElement(')
        replicate = execution.block(packed, 'bool ReplicateElement(')
        source = r'''
#include <array>
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <cstring>
using VectorRegisterImage=std::array<uint8_t,32>;
struct LsxMachineImage { VectorRegisterImage lane{}; };
struct DecodeSummary {};
constexpr int X86_OPERAND_TYPE_MEMORY=2,X86_OPERAND_TYPE_REGISTER=1;
struct LsxOperandRecord { int type{X86_OPERAND_TYPE_REGISTER}; struct {int value{};} reg; uint64_t scalar{}; };
size_t readBytes=0;
size_t accessibleBytes=0;
uint64_t ResolveGuestOperandAddress(const LsxMachineImage&,const DecodeSummary&,const LsxOperandRecord&o){return o.scalar;}
uint64_t LoadGuestScalar(uint64_t address,size_t bytes){assert(bytes==accessibleBytes);readBytes=bytes;uint64_t v=0;std::memcpy(&v,reinterpret_cast<const void*>(address),bytes);return v;}
bool TryDecodeXmmRegister(int reg,size_t&index){index=0;return reg==0;}
const uint8_t* XmmLane(const LsxMachineImage&s,size_t){return s.lane.data();}
template<class T> T LoadUnaligned(const uint8_t*p){T v;std::memcpy(&v,p,sizeof(T));return v;}
''' + scalar + r'''
bool ReadScalar64(const LsxMachineImage&s,const DecodeSummary&d,const LsxOperandRecord&o,uint64_t&v){return ReadScalarLane(s,d,o,v);}
bool ReadScalar32(const LsxMachineImage&s,const DecodeSummary&d,const LsxOperandRecord&o,uint32_t&v){return ReadScalarLane(s,d,o,v);}
''' + reader + r'''
namespace VectorSemantic {
constexpr size_t kMaximumVectorBytes=32;
bool WriteLane(void*p,uint64_t bits,size_t bytes){std::memcpy(p,&bits,bytes);return true;}
''' + replicate + r'''
}
struct Instruction {DecodeSummary decoded; std::array<LsxOperandRecord,2> operands;};
struct Transaction {
 LsxMachineImage machine; Instruction instruction; VectorRegisterImage output{};
 size_t bytes=32;bool published=false;
 size_t Width(){return bytes;}
 bool Read(unsigned,VectorRegisterImage&v){v=machine.lane;return true;}
 bool PublishIf(bool ready){published=ready;return ready;}
''' + broadcast + r'''
};
int main(){
 for(size_t small:{1,2})for(size_t width:{16,32})for(bool memory:{false,true}){
  Transaction t;t.bytes=width;t.output.fill(0xaa);
  uint64_t value=0xfedcba987654b281ULL;std::memcpy(t.machine.lane.data(),&value,8);
  t.instruction.operands[1]={memory?X86_OPERAND_TYPE_MEMORY:X86_OPERAND_TYPE_REGISTER,{0},reinterpret_cast<uint64_t>(&value)};
  readBytes=0;accessibleBytes=small;
#if defined(LSX4_PS5_DESKTOP_PATH)
  assert(t.BroadcastElement(small)&&t.published&&readBytes==(memory?small:0));
  for(size_t i=0;i<width;++i)assert(t.output[i]==(i%small?0xb2:0x81));
  for(size_t i=width;i<32;++i)assert(t.output[i]==0);
#else
  assert(!t.BroadcastElement(small)&&!t.published&&readBytes==0);
#endif
  t.instruction.operands[1].type=0;t.published=false;t.output.fill(0xa5);
  assert(!t.BroadcastElement(small)&&!t.published);
  for(auto v:t.output)assert(v==0xa5);
 }
 for(size_t width:{4,8}){
  LsxMachineImage s;DecodeSummary d;uint64_t value=0xfedcba987654b281ULL;
  LsxOperandRecord o{X86_OPERAND_TYPE_MEMORY,{0},reinterpret_cast<uint64_t>(&value)};accessibleBytes=width;
  uint64_t bits=0;assert(ReadScalarLaneBits(s,d,o,width,bits)&&readBytes==width);
  assert(bits==(width==4?0x7654b281ULL:value));
 }
 for(size_t invalid:{0,3,16}){uint64_t bits=~0ULL;LsxMachineImage s;DecodeSummary d;LsxOperandRecord o;
  assert(!ReadScalarLaneBits(s,d,o,invalid,bits)&&bits==0);}
}
'''
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n'+source)
        self.execute(source)


if __name__ == '__main__':
    unittest.main()
