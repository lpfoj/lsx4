"""Production Gen5 borrow decode/lowering/emission, with a 64-bit oracle.

LLVM GFX10 VOP2 0x29/0x2a are sub/subrev with per-lane borrow, not FMAC.
"""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]
GEN5=ROOT / 'third_party/gen5_shader_translator/src/graphics/shader/recompiler'

class Ps5VectorBorrow(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_production_spirv_borrow_boundaries_aliases_and_old_two_source_route(self):
        text=(GEN5/'spirvEmitter/spirvEmitterAluOps.cpp').read_text(encoding='utf-8')
        fn=execution.block(text,'void EmitISubBorrowU32(')
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <initializer_list>
#include <random>
enum {OpISub,OpUGreaterThan,OpSelect,OpLogicalOr};
namespace IR{struct Instruction{std::array<unsigned,3> src{1,2,3};unsigned src_count=3,dst=1,dst2=3;};}
struct Builder{std::array<uint32_t,128> values{};unsigned next=8;
 unsigned AllocateId(){assert(next<128);return next++;}
 void AddFunction(std::initializer_list<unsigned> op){auto p=op.begin();auto id=p[2],a=values[p[3]],b=values[p[4]];
 switch(p[0]){case OpISub:values[id]=a-b;break;case OpUGreaterThan:values[id]=a>b;break;
 case OpSelect:values[id]=a?b:values[p[5]];break;case OpLogicalOr:values[id]=a||b;break;default:assert(false);}}
};
struct EmitterState{Builder builder;unsigned uint_type=0,bool_type=0,lane=0,width=64;bool active=true;uint64_t vcc=0;};
unsigned EmitValueLoad(EmitterState&,unsigned r){return r;}
unsigned ConstantU32(EmitterState& s,unsigned v){auto id=s.builder.AllocateId();s.builder.values[id]=v;return id;}
unsigned EmitLaneMaskOperandActiveBool(EmitterState& s,unsigned r){assert(r==3);return ConstantU32(s,(s.vcc>>s.lane)&1);}
unsigned EmitLogicalOrBool(EmitterState& s,unsigned a,unsigned b){auto id=s.builder.AllocateId();s.builder.AddFunction({OpLogicalOr,0,id,a,b});return id;}
void EmitStoreU32(EmitterState& s,unsigned r,unsigned v){if(s.active)s.builder.values[r]=s.builder.values[v];}
void EmitLaneMaskPairFromBool(EmitterState& s,unsigned r,unsigned v){assert(r==3);if(s.active){auto bit=uint64_t(1)<<s.lane;
 s.vcc=(s.vcc&~bit)|(s.builder.values[v]?bit:0);}}
''' + fn + r'''
int main(){std::mt19937 random(9841);
 auto check=[](uint32_t a,uint32_t b,bool input,unsigned count,unsigned lane,bool active){
 EmitterState s;s.lane=lane;s.active=active;s.vcc=0x5a5a123498761234ull;
 auto bit=uint64_t(1)<<lane;s.vcc=(s.vcc&~bit)|(input?bit:0);auto before=s.vcc;
 s.builder.values[1]=a;s.builder.values[2]=b;IR::Instruction inst;inst.src_count=count;
 EmitISubBorrowU32(s,inst);auto full=uint64_t(b)+(count==3?input:0);
 assert(s.builder.values[1]==(active?uint32_t(uint64_t(a)-full):a));
 assert((s.vcc&~bit)==(before&~bit));assert(bool(s.vcc&bit)==(active?uint64_t(a)<full:input));
 };
 std::array<uint32_t,6> edges{0,1,2,0x7fffffff,0x80000000,UINT32_MAX};
 for(unsigned count:{2u,3u})for(unsigned lane:{0u,1u,31u,32u,63u})for(bool active:{false,true})
 for(bool input:{false,true})for(auto a:edges)for(auto b:edges)check(a,b,input,count,lane,active);
 for(unsigned i=0;i<3000;++i){auto a=random(),b=random();check(a,b,i&1,3,i%64,true);}
}
''')

    def test_production_decode_and_reverse_lowering(self):
        text=(GEN5/'VectorAluOps.cpp').read_text(encoding='utf-8')
        enum=execution.block((GEN5/'ShaderDecoder.h').read_text(encoding='utf-8'),'enum class Opcode {')+';'
        table=execution.block(text,'constexpr OpcodeMap VOP2_OPS[] =')+';'
        lower=execution.block((GEN5/'shaderIR/ShaderIR.cpp').read_text(encoding='utf-8'),'bool LowerVectorSubBorrow(')
        self.execute('#include <array>\n#include <cassert>\n#include <cstdint>\n#include <vector>\n#include <string>\nnamespace Decoder{'+enum+r'''
struct Instruction{unsigned pc=0,dst=1,dst2=3,src0=10,src1=20,src2=30;Opcode opcode;};}
using Decoder::Opcode;struct OpcodeMap{unsigned opcode;Opcode ir;};
''' + table + r'''
namespace Ir{enum class Opcode{ISubBorrowU32};struct Instruction{unsigned pc,dst,dst2,src_count;Opcode op;std::array<unsigned,3> src;};}
using Ir::Instruction;struct BasicBlock{std::vector<Instruction> instructions;};
bool LowerRegisterOperand(unsigned a,unsigned& b,std::string*){b=a;return true;}
bool LowerSourceOperand(unsigned a,unsigned& b,std::string*){b=a;return true;}
namespace Lower{using Ir::Opcode;
''' + lower + r'''}
int main(){for(unsigned op:{0x29u,0x2au}){unsigned found=0;for(auto row:VOP2_OPS)if(row.opcode==op){
 ++found;Decoder::Instruction d;d.opcode=row.ir;assert(d.opcode==(op==0x29?Opcode::VSubbU32:Opcode::VSubbrevU32));
 BasicBlock block;assert(Lower::LowerVectorSubBorrow(d,block,nullptr));auto i=block.instructions.at(0);
 assert(i.op==Ir::Opcode::ISubBorrowU32&&i.src_count==3&&i.dst==1&&i.dst2==3&&i.src[2]==30);
 assert(i.src[0]==(op==0x29?10:20)&&i.src[1]==(op==0x29?20:10));}assert(found==1);}}
''')
        finalize=execution.block(text,'bool FinalizeVop2Instruction(')
        for op in ('VSubbU32','VSubbrevU32'):
            self.assertIn('case Opcode::'+op+':',finalize)
        self.assertIn('inst.src2.kind = OperandKind::VccLo;',finalize)
        self.assertIn('inst.opcode == Opcode::VSubbrevU32 && opcode == 0x12au',text)

if __name__=='__main__':unittest.main()
