"""Production bounded shader-window retries and GDS offset address emission."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]
GEN5=ROOT / 'third_party/gen5_shader_translator/src/graphics/shader/recompiler'
class Ps5ShaderBoundary(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_long_shader_validated_growth_errors_and_overflow(self):
        header=(ROOT/'src/executor/ps5_desktop/bounded_shader_compile.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <array>
#include <cassert>
#include <cstring>
using namespace Lsx4::Ps5Desktop;
int main(){std::array<uint32_t,32768> memory{};memory[5000]=0xbf810000;
 std::string error;unsigned reads=0,attempts=0;bool readable=true;
 auto read=[&](uint64_t a,void* out,size_t n){assert(a==0x1000&&n<=sizeof(memory));++reads;
  if(!readable)return false;std::memcpy(out,memory.data(),n);return true;};
 auto compile=[&](std::span<const uint32_t> code,std::string& e){++attempts;
  if(code.size()>5000&&code[5000]==0xbf810000)return true;
  e="shader decode reached the code boundary before S_ENDPGM";return false;};
 std::span<const uint32_t> initial(memory.data(),4096);
 assert(CompileBoundedShader(0x1000,initial,read,compile,error)&&reads==1&&attempts==2);
 assert(error.empty()); // A successful enlargement must not retain the old failure.
 readable=false;reads=attempts=0;
 assert(!CompileBoundedShader(0x1000,initial,read,compile,error)&&reads==1&&attempts==1);
 assert(error=="shader decode boundary expansion is not fully readable");
 readable=true;reads=attempts=0;
 auto unsupported=[&](auto,std::string& e){++attempts;e="unsupported instruction";return false;};
 assert(!CompileBoundedShader(0x1000,initial,read,unsupported,error)&&!reads&&attempts==1);
 memory[5000]=0;reads=attempts=0;
 assert(!CompileBoundedShader(0x1000,initial,read,compile,error)&&reads==3&&attempts==4);
 reads=attempts=0;
 assert(!CompileBoundedShader(UINT64_MAX-8,initial,read,compile,error)&&!reads&&attempts==1);
 assert(error=="shader read range overflows");
 assert(!CompileBoundedShader(0x1000,{},read,compile,error));
}
''')
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        helper=execution.block(source,'bool TryCompileBoundedGen5(')
        self.assertIn('TryReadGuestBytes(address,out,bytes)',helper)
        self.assertIn('spirv.clear();if(info)*info={}',helper)
        self.assertEqual(source.count('TryCompileBoundedGen5('),3)

    def test_gds_counter_offsets_use_production_address_without_decoder_rejection(self):
        source=(GEN5/'spirvEmitter/spirvEmitterMemory.cpp').read_text(encoding='utf-8')
        struct=execution.block(source,'struct DsCounterAddress {')+';'
        fn=execution.block(source,'DsCounterAddress EmitAppendConsumeAddress(')
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <initializer_list>
enum{OpShiftRightLogical,OpBitwiseAnd,OpIAdd,OpULessThan};
namespace IR{struct Instruction{unsigned src_count=1;std::array<unsigned,1> src{1};struct{unsigned offset;} memory;};}
struct Builder{std::array<unsigned,128> v{};unsigned next=8;unsigned AllocateId(){return next++;}
 void AddFunction(std::initializer_list<unsigned> op){auto p=op.begin();auto a=v[p[3]],b=v[p[4]];
 switch(p[0]){case OpShiftRightLogical:v[p[2]]=a>>b;break;case OpBitwiseAnd:v[p[2]]=a&b;break;
 case OpIAdd:v[p[2]]=a+b;break;case OpULessThan:v[p[2]]=a<b;break;default:assert(false);}}};
struct EmitterState{Builder builder;unsigned uint_type=0,bool_type=0;};
unsigned EmitValueLoad(EmitterState&,unsigned r){return r;}
unsigned ConstantU32(EmitterState& s,unsigned n){auto id=s.builder.AllocateId();s.builder.v[id]=n;return id;}
''' + struct + fn + r'''
int main(){for(unsigned base:{0u,4u,1024u})for(unsigned off:{0u,8u,16u,65532u}){
 EmitterState s;s.builder.v[1]=(base<<16)|65535;IR::Instruction i;i.memory.offset=off;
 auto a=EmitAppendConsumeAddress(s,i);assert(s.builder.v[a.index]==(base+off)/4);
 assert(s.builder.v[a.size]==65535&&s.builder.v[a.in_lds_bounds]==(off+3<65535));}}
''')
        decoder=(GEN5/'MemoryOps.cpp').read_text(encoding='utf-8')
        self.assertNotIn('GDS append/consume requires a zero instruction offset',decoder)
        emitter=execution.block(source,'void EmitDsAppendConsume(')
        self.assertIn('EmitGdsElementInBounds(state, address.index)',emitter)
        self.assertIn('first_active',emitter)

    def test_gds_offset_full_production_validator_preserves_invalid_contract_rejections(self):
        text=(GEN5/'SpirvEmitter.cpp').read_text(encoding='utf-8')
        types=(GEN5/'ShaderIR.h').read_text(encoding='utf-8')
        enums=''.join(execution.block(types,'enum class '+name+' {')+';' for name in
                      ('Opcode','ResourceKind','OperandKind'))
        names=('IsBufferLoad','IsBufferStore','IsFlatLoad','IsFlatStore','IsDsKind',
               'IsDsRead','IsDsWrite','IsAtomic')
        helpers=''.join(execution.block(text,'bool '+name+'(') for name in names)
        helpers+=execution.block(text,'uint32_t BufferAddressOperandCount(')
        validator=execution.block(text,'bool ValidateInstructionContract(')
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <string>
namespace IR {
''' + enums + r'''
enum class RegisterFile {Vector,Scalar};
struct Operand {OperandKind kind=OperandKind::Register;
 struct {RegisterFile file=RegisterFile::Vector;uint32_t index=0;} reg;};
struct Instruction {Opcode op{};uint32_t src_count=1;std::array<Operand,4> src{};
 Operand dst;
 struct {ResourceKind kind=ResourceKind::Gds;uint32_t resource=0,offset=0;
         uint32_t image_address_components=0,data_dwords=0,image_nsa_dwords=0,image_sample_flags=0;
         bool idxen=false,offen=false;} memory;};}
namespace Decoder {constexpr uint32_t ImageSampleFlagA16=1;}
bool Fail(std::string* error,const char* message){if(error)*error=message;return false;}
''' + helpers + validator + r'''
int main(){for(auto op:{IR::Opcode::DsAppend,IR::Opcode::DsConsume})
 for(auto kind:{IR::ResourceKind::Lds,IR::ResourceKind::Gds})
 for(unsigned offset:{0u,8u,16u,65532u}){
  IR::Instruction i;i.op=op;i.memory.kind=kind;i.memory.offset=offset;
  assert(ValidateInstructionContract(i,nullptr));
  i.memory.resource=1;assert(!ValidateInstructionContract(i,nullptr));i.memory.resource=0;
  i.src_count=0;assert(!ValidateInstructionContract(i,nullptr));
  i.src_count=2;assert(!ValidateInstructionContract(i,nullptr));i.src_count=1;
  i.dst.kind=IR::OperandKind::Null;assert(!ValidateInstructionContract(i,nullptr));
  i.dst.kind=IR::OperandKind::Register;i.memory.kind=IR::ResourceKind::Buffer;
  assert(!ValidateInstructionContract(i,nullptr));
 }
 IR::Instruction i;i.op=IR::Opcode::DsReadB32;i.src_count=5;
 assert(!ValidateInstructionContract(i,nullptr));
}
''')

if __name__=='__main__':unittest.main()
