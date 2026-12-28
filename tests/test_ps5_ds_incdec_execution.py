"""Execute production bounded DS atomics, including competing CAS retries.

AMD ISA semantics and the pinned Gen5 translator SharedAtomicInc/Dec32.
No real Vulkan driver/gameplay claim is made by this interpreter test.
"""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
GEN5 = ROOT / 'third_party/gen5_shader_translator/src/graphics/shader/recompiler'


class Ps5DsIncDec(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_production_cas_linearization_wrap_limits_and_bounds(self):
        text = (GEN5 / 'spirvEmitter/spirvEmitterMemory.cpp').read_text(encoding='utf-8')
        cas = execution.block(text, 'uint32_t EmitAtomicUpdateU32(')
        emit = execution.block(text, 'void EmitDsIncDecU32(')
        guarded = execution.block((GEN5 / 'spirvEmitter/spirvEmitterInternal.h').read_text(encoding='utf-8'), 'void EmitIfCondition(')
        exec_guard = execution.block((GEN5 / 'spirvEmitter/spirvEmitterInternal.h').read_text(encoding='utf-8'), 'void EmitGuardedByExec(')
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <initializer_list>
#include <random>
#include <set>
#include <unordered_map>
#include <vector>
enum : unsigned {OpBranch,OpLabel,OpAtomicLoad,OpPhi,OpAtomicCompareExchange,OpIEqual,
 OpLoopMerge,OpBranchConditional,OpMemoryBarrier,OpUGreaterThan,OpUGreaterThanEqual,
 OpISub,OpIAdd,OpSelect,OpLogicalOr,OpSelectionMerge,OpStoreResult};
constexpr unsigned ScopeWorkgroup=2,ScopeDevice=1,MemorySemanticsWorkgroupMemory=256,
 MemorySemanticsUniformMemory=64,MemorySemanticsNone=0,MemorySemanticsAcquireRelease=8,LoopControlNone=0,SelectionControlNone=0;
namespace IR{enum class ResourceKind{Lds,Gds};struct Operand{unsigned id;};
 struct Instruction{std::array<Operand,2> src{{{1},{2}}};struct {ResourceKind kind; } memory;
 unsigned dst=1,pc=0;};}
struct Builder{
 unsigned next=16;std::array<uint32_t,512> values{};std::vector<std::vector<unsigned>> code{{OpLabel,8}};
 unsigned AllocateId(){assert(next<512);return next++;}
 void AddFunction(std::initializer_list<unsigned> op){code.emplace_back(op);}
};
struct EmitterState{Builder builder;unsigned uint_type=0,bool_type=0,result_id=0;
 unsigned pointer_calls=0,limit_dwords=8;bool exec_active=true;};
unsigned ConstantU32(EmitterState& s,unsigned value){auto id=s.builder.AllocateId();s.builder.values[id]=value;return id;}
unsigned EmitExecActiveBool(EmitterState& s){return ConstantU32(s,s.exec_active);}
unsigned EmitDwordIndex(EmitterState&,const IR::Instruction&,unsigned a,unsigned b){assert(a==1&&b==1);return 2;}
unsigned EmitGdsElementInBounds(EmitterState& s,unsigned i){return ConstantU32(s,s.builder.values[i]<s.limit_dwords);}
unsigned EmitLdsElementInBounds(EmitterState& s,unsigned i){return EmitGdsElementInBounds(s,i);}
unsigned EmitValueLoad(EmitterState&,IR::Operand a){return a.id;}
unsigned EmitMemoryElementPointer(EmitterState& s,decltype(IR::Instruction::memory),unsigned i,unsigned){
 ++s.pointer_calls;return 3;}
unsigned EmitSelectU32Value(EmitterState& s,unsigned c,unsigned a,unsigned b){auto id=s.builder.AllocateId();s.builder.AddFunction({OpSelect,0,id,c,a,b});return id;}
unsigned EmitLogicalOrBool(EmitterState& s,unsigned a,unsigned b){auto id=s.builder.AllocateId();s.builder.AddFunction({OpLogicalOr,0,id,a,b});return id;}
void EmitStoreU32(EmitterState& s,unsigned dst,unsigned value){if(dst){s.result_id=4;s.builder.AddFunction({OpStoreResult,4,value});}}
template<class Fn>
''' + guarded + '\ntemplate<class Fn>\n' + exec_guard + '\ntemplate<class Fn>\n' + cas + '\n' + emit + r'''
struct Outcome{uint32_t memory,returned;unsigned attempts,barriers;};
Outcome Run(EmitterState& s,uint32_t initial,const std::vector<uint32_t>& interference,
            IR::ResourceKind kind){
 auto& v=s.builder.values;std::unordered_map<unsigned,size_t> labels;
 for(size_t i=0;i<s.builder.code.size();++i)if(s.builder.code[i][0]==OpLabel)labels[s.builder.code[i][1]]=i;
 // Validate Phi labels against actual CFG predecessor sets, not an interpreter
 // shortcut that evaluates a nested conditional callback during code generation.
 std::unordered_map<unsigned,std::set<unsigned>> predecessors;
 unsigned current=0;for(auto p:s.builder.code){
  if(p[0]==OpLabel)current=p[1];
  if(p[0]==OpBranch)predecessors[p[1]].insert(current);
  if(p[0]==OpBranchConditional){predecessors[p[2]].insert(current);predecessors[p[3]].insert(current);}
 }
 current=0;for(auto p:s.builder.code){if(p[0]==OpLabel)current=p[1];
  if(p[0]==OpPhi)assert((predecessors[current]==std::set<unsigned>{p[4],p[6]}));}
 uint32_t memory=initial;unsigned block=0,previous=0,attempts=0,barriers=0,steps=0;
 for(size_t pc=0;pc<s.builder.code.size();++pc){assert(++steps<1000);auto p=s.builder.code[pc];
  switch(p[0]){
   case OpBranch:previous=block;pc=labels.at(p[1])-1;break;
   case OpLabel:block=p[1];break;
   case OpAtomicLoad:assert(v[p[4]]==(kind==IR::ResourceKind::Lds?ScopeWorkgroup:ScopeDevice));v[p[2]]=memory;break;
   case OpPhi:assert(previous==p[4]||previous==p[6]);v[p[2]]=v[previous==p[4]?p[3]:p[5]];break;
   case OpAtomicCompareExchange:{assert(v[p[4]]==(kind==IR::ResourceKind::Lds?ScopeWorkgroup:ScopeDevice));
    if(attempts<interference.size())memory=interference[attempts];++attempts;
    auto old=memory;if(old==v[p[8]])memory=v[p[7]];v[p[2]]=old;break;}
   case OpIEqual:v[p[2]]=v[p[3]]==v[p[4]];break;
   case OpUGreaterThan:v[p[2]]=v[p[3]]>v[p[4]];break;
   case OpUGreaterThanEqual:v[p[2]]=v[p[3]]>=v[p[4]];break;
   case OpISub:v[p[2]]=v[p[3]]-v[p[4]];break;
   case OpIAdd:v[p[2]]=v[p[3]]+v[p[4]];break;
   case OpSelect:v[p[2]]=v[p[3]]?v[p[4]]:v[p[5]];break;
   case OpLogicalOr:v[p[2]]=v[p[3]]||v[p[4]];break;
   case OpLoopMerge:case OpSelectionMerge:break;
   case OpStoreResult:v[p[1]]=v[p[2]];break;
   case OpBranchConditional:previous=block;pc=labels.at(v[p[1]]?p[2]:p[3])-1;break;
   case OpMemoryBarrier:assert(v[p[1]]==(kind==IR::ResourceKind::Lds?ScopeWorkgroup:ScopeDevice));
    assert(v[p[2]]==(MemorySemanticsAcquireRelease|(kind==IR::ResourceKind::Lds?MemorySemanticsWorkgroupMemory:MemorySemanticsUniformMemory)));++barriers;break;
   default:assert(false);
  }
 }
 return {memory,s.result_id?v[s.result_id]:0,attempts,barriers};
}
uint32_t Oracle(uint32_t old,uint32_t limit,bool decrement){
 if(decrement){if(old==0||old>limit)return limit;return old-1;}
 if(old>=limit)return 0;return old+1;
}
int main(){std::mt19937 rng(3438);
 for(auto kind:{IR::ResourceKind::Lds,IR::ResourceKind::Gds})for(bool dec:{false,true})
 for(bool returns:{false,true})for(unsigned trial=0;trial<1000;++trial){
  uint32_t limit=trial<4?std::array<uint32_t,4>{0,1,0x7fffffff,UINT32_MAX}[trial]:rng();
  uint32_t old=trial<8?std::array<uint32_t,8>{0,1,UINT32_MAX,0x80000000,limit,limit-1,limit+1,2}[trial]:rng();
  for(unsigned retries=0;retries<4;++retries){EmitterState s;s.builder.values[1]=limit;s.builder.values[2]=3;
   IR::Instruction inst;inst.memory.kind=kind;inst.dst=returns?1:0;
   EmitGuardedByExec(s,[&]{EmitDsIncDecU32(s,inst,dec);});
   std::vector<uint32_t> conflicts;auto linearized=old;
   for(unsigned i=0;i<retries;++i){linearized+=17;conflicts.push_back(linearized);}
   auto result=Run(s,old,conflicts,kind);assert(s.pointer_calls==1&&result.attempts==retries+1);
   assert(result.memory==Oracle(linearized,limit,dec)&&result.returned==(returns?linearized:0)&&result.barriers==1);
  }
 }
 // Neither out-of-range LDS nor GDS may create a pointer or modify memory.
 for(auto kind:{IR::ResourceKind::Lds,IR::ResourceKind::Gds}){
  EmitterState s;s.builder.values[1]=9;s.builder.values[2]=s.limit_dwords;
  IR::Instruction inst;inst.memory.kind=kind;EmitDsIncDecU32(s,inst,false);
  auto result=Run(s,42,{},kind);assert(result.memory==42&&result.returned==0&&!result.attempts&&!result.barriers);
 }
 // Inactive EXEC lanes must not write either the DS storage or destination.
 for(auto kind:{IR::ResourceKind::Lds,IR::ResourceKind::Gds}){
  EmitterState s;s.exec_active=false;s.builder.values[1]=9;s.builder.values[2]=3;s.builder.values[4]=0x12345678;
  IR::Instruction inst;inst.memory.kind=kind;
  EmitGuardedByExec(s,[&]{EmitDsIncDecU32(s,inst,true);});
  auto result=Run(s,42,{},kind);assert(result.memory==42&&result.returned==0x12345678&&!result.attempts&&!result.barriers);
 }
}
''')

    def test_decode_lowering_validation_and_exec_dispatch(self):
        memory = (GEN5 / 'MemoryOps.cpp').read_text(encoding='utf-8')
        enum = execution.block((GEN5 / 'ShaderDecoder.h').read_text(encoding='utf-8'), 'enum class Opcode {') + ';'
        table = execution.block(memory, 'constexpr MemoryOpcodeInfo DS_OPS[] =') + ';'
        self.execute('#include <cstdint>\n#include <cassert>\n' + enum + r'''
struct MemoryOpcodeInfo{uint32_t opcode;Opcode decoded;uint32_t data_dwords,data_bits;bool data_signed=false,typed=false,formatted=false;};
''' + table + execution.block(memory, 'bool IsDsWriteOpcode(') + execution.block(memory, 'bool IsDsAtomicOpcode(') + execution.block(memory, 'uint32_t DsSourceCount(') + r'''
int main(){unsigned count=0;for(auto row:DS_OPS){Opcode want;
 switch(row.opcode){case 3:want=Opcode::DsIncU32;break;case 4:want=Opcode::DsDecU32;break;
 case 0x23:want=Opcode::DsIncRtnU32;break;case 0x24:want=Opcode::DsDecRtnU32;break;default:continue;}
 assert(row.decoded==want&&row.data_dwords==1&&row.data_bits==32&&IsDsAtomicOpcode(want)&&DsSourceCount(want)==2);++count;
 }assert(count==4);}
''')
        lower = (GEN5 / 'shaderIR/ShaderIRMemory.cpp').read_text(encoding='utf-8')
        dispatch = (GEN5 / 'spirvEmitter/spirvEmitterControlFlow.cpp').read_text(encoding='utf-8')
        for suffix, operation in [('Inc', 'false'), ('Dec', 'true')]:
            for return_suffix, returns in [('', 'false'), ('Rtn', 'true')]:
                self.assertIn(f'case Decoder::Opcode::Ds{suffix}{return_suffix}U32:\n\t\t\treturn LowerDsAtomicU32(decoded, block, Opcode::Atomic{suffix}U32, {returns}, error);', lower)
            self.assertIn(f'EmitGuardedByExec(state, [&]() {{ EmitDsIncDecU32(state, inst, {operation}); }});', dispatch)
        validation = (GEN5 / 'SpirvEmitter.cpp').read_text(encoding='utf-8')
        self.assertIn('bounded DS atomic requires LDS or GDS storage', validation)
        self.assertIn('return_old ? OperandKind::Register : OperandKind::Null', lower)


if __name__ == '__main__':
    unittest.main()
