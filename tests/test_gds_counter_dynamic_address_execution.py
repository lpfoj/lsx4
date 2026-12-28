"""Execute production GDS address lowering with dispatch-mutable SSA doubles."""
from pathlib import Path
import unittest
import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
SHADER = ROOT / 'funnel-arm/src/shader_recompiler'


class GdsCounterDynamicAddress(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_one_lowered_graph_reads_each_dispatch_and_preserves_old_address_math(self):
        source = (SHADER / 'ir/passes/resource_tracking_pass.cpp').read_text()
        lower = execution.block(source, 'IR::U32 LowerGdsCounterAddress(')
        self.assertNotIn('info.user_data', lower)
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <deque>
#include <functional>
#include <optional>
#include <stdexcept>
#include <vector>
using u32=uint32_t;
#define ASSERT_MSG(c,...) do {if(!(c)) throw std::runtime_error("unresolved");} while(0)
namespace IR {
enum class Opcode {GetUserData,IAdd32,Other};
struct Inst;
struct Value {
 bool immediate=true; u32 number=0; Inst* inst=nullptr;
 bool IsImmediate() const {return immediate;}
 u32 U32() const {assert(immediate);return number;}
 u32 ScalarReg() const {return U32();}
 const Inst* InstRecursive() const {assert(!immediate);return inst;}
};
struct Inst {
 Opcode op; std::vector<Value> args;
 Opcode GetOpcode()const{return op;}
 const Value& Arg(size_t n)const{return args.at(n);}
};
template<class Pred> auto BreadthFirstSearch(const Inst* value,Pred pred) {
 std::deque<const Inst*> pending{value};
 while(!pending.empty()) {auto* i=pending.front();pending.pop_front();
  if(auto result=pred(i)) return result;
  for(const auto& v:i->args) if(!v.IsImmediate())pending.push_back(v.InstRecursive());
 }
 return std::optional<const Inst*>{};
}
struct U32 {std::function<u32()> eval;};
struct IREmitter {
 std::array<u32,16> user{};
 U32 Imm32(u32 n){return {[n]{return n;}};}
 U32 GetUserData(u32 n){return {[this,n]{return user.at(n);}};}
 U32 IAdd(U32 a,U32 b){return {[a,b]{return a.eval()+b.eval();}};}
 U32 ShiftRightLogical(U32 a,U32 b){return {[a,b]{return a.eval()>>b.eval();}};}
 U32 BitwiseAnd(U32 a,U32 b){return {[a,b]{return a.eval()&b.eval();}};}
};
}
''' + lower + r'''
int main(){
 IR::IREmitter ir;
 // Compile once, then change push constants repeatedly. This fails if the
 // implementation substitutes the initial dispatch value for GetUserData.
 IR::Inst ud{IR::Opcode::GetUserData,{{true,7,nullptr}}};
 IR::Value dynamic{false,0,&ud};
 for(u32 off:{0u,4u,8u,0xfffcu,0xffffu,0xffffffffu}) {
  IR::Inst add{IR::Opcode::IAdd32,{dynamic,{true,off,nullptr}}};
  auto graph=LowerGdsCounterAddress(ir,{false,0,&add});
  for(u32 high=0;high<65536;++high) {
   ir.user[7]=(high<<16)|0xfaceu;
   assert(graph.eval()==(((high+off)&0xffffu)>>2));
  }
  ir.user[7]=0xbe800123;u32 slot0=graph.eval();
  ir.user[7]=0xbea04567;u32 slot1=graph.eval();
  assert(slot0!=slot1);
 }
 auto direct=LowerGdsCounterAddress(ir,dynamic);
 for(u32 value:{0u,1u,0xffffu,0x12345678u,0xbe800000u,0xbea00000u,0xffffffffu}) {
  ir.user[7]=value; assert(direct.eval()==((value>>16)>>2));
  auto immediate=LowerGdsCounterAddress(ir,{true,value,nullptr});
  assert(immediate.eval()==((value&0xffffu)>>2));
 }
 IR::Inst unknown{IR::Opcode::Other,{}};
 bool rejected=false;
 try {LowerGdsCounterAddress(ir,{false,0,&unknown});}
 catch(const std::runtime_error&) {rejected=true;}
 assert(rejected);
}
''')

    def test_atomic_backend_preserves_dynamic_index_and_atomic_contract(self):
        source = (SHADER / 'backend/spirv/emit_spirv_atomic.cpp').read_text()
        functions = '\n'.join(execution.block(source, 'Id Emit' + name + '(')
                              for name in ('DataAppend', 'DataConsume'))
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <utility>
using u32=uint32_t;
struct Id {u32 value;};
enum class PointerType {U32};
struct Buffer {
 std::pair<Id,Id> Alias(PointerType t) const {
  assert(t==PointerType::U32);return {{42},{43}};
 }
};
struct EmitContext {
 std::array<Buffer,3> buffers;
 std::array<Id,2> U32{{{0},{44}}};
 Id u32_zero_value{45};u32 index=0,operation=0;
 Id OpAccessChain(Id type,Id id,Id zero,Id dynamic) {
  assert(type.value==43&&id.value==42&&zero.value==45);
  index=dynamic.value;return {46};
 }
 Id OpAtomicIIncrement(Id type,Id ptr,Id scope,Id sem) {
  assert(type.value==44&&ptr.value==46&&scope.value==47&&sem.value==48);
  operation=1;return {49};
 }
 Id OpAtomicIDecrement(Id type,Id ptr,Id scope,Id sem) {
  assert(type.value==44&&ptr.value==46&&scope.value==47&&sem.value==48);
  operation=2;return {50};
 }
};
std::pair<Id,Id> AtomicArgs(EmitContext&){return {{47},{48}};}
''' + functions + r'''
int main(){
 EmitContext ctx;
 assert(EmitDataAppend(ctx,{101},2).value==49);
 assert(ctx.index==101&&ctx.operation==1);
 assert(EmitDataConsume(ctx,{102},1).value==50);
 assert(ctx.index==102&&ctx.operation==2);
}
''')
        declarations = (SHADER / 'backend/spirv/emit_spirv_instructions.h').read_text()
        for name in ('DataAppend', 'DataConsume'):
            self.assertIn(f'Id Emit{name}(EmitContext& ctx, Id gds_addr, u32 binding);', declarations)
        pipeline = (SHADER / 'recompiler.cpp').read_text()
        self.assertLess(pipeline.index('ResourceTrackingPass('),
                        pipeline.index('CollectShaderInfoPass('))
        collection = (SHADER / 'ir/passes/shader_info_collection_pass.cpp').read_text()
        self.assertIn('info.ud_mask.Set(inst.Arg(0).ScalarReg());', collection)


if __name__ == '__main__':
    unittest.main()
