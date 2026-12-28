"""Execute the PS5-only post-specialization register-IR repair."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
GEN5 = ROOT / 'third_party/gen5_shader_translator/src/graphics/shader/recompiler'


class ParallelBufferLoad(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_real_ir_types_and_parallel_address_semantics(self):
        ir = (GEN5 / 'ShaderIR.h').read_text()

        types = '\n'.join(execution.block(ir, token) + ';' for token in (
            'enum class Opcode {', 'enum class RegisterFile {', 'struct Register {',
            'enum class OperandKind {', 'struct Operand {', 'enum class ResourceKind {',
            'struct MemoryInfo {', 'enum class ExportTargetKind {', 'struct ExportInfo {',
            'struct InputInfo {', 'enum class SaveexecMode {', 'struct Instruction {'))
        header = (ROOT / 'src/executor/ps5_desktop/gen5_parallel_buffer_load.h').as_posix()
        self.execute(r'''
#include <array>
#include <cassert>
#include <vector>
#include <cstdint>
#include <map>
namespace Decoder { enum class ImageDimension {Unknown}; constexpr unsigned MaxImageNsaAddressComponents=13; }
''' + types + '\n#include "' + header + '"\n' + r'''
struct Block {std::vector<Instruction> instructions;};
struct Program {std::vector<Block> blocks;};
Operand reg(unsigned i) {Operand x;x.kind=OperandKind::Register;x.reg={RegisterFile::Vector,i};return x;}
Program make(unsigned n,unsigned src=0,bool two=false) {
 Program p{{{}}};
 for(unsigned i=0;i<n;++i){Instruction x;x.op=Opcode::BufferLoadDword;x.pc=100;x.dst=reg(i);
 x.src_count=two?2:1;x.src[0]=reg(src);if(two)x.src[1]=reg(1);
 x.memory.data_bits=32;x.memory.component_count=n;x.memory.component_index=i;
 x.memory.offset=i*4;x.memory.resource=7;x.memory.kind=ResourceKind::Buffer;
 p.blocks[0].instructions.push_back(x);}return p;
}
using Regs=std::array<uint32_t,5000>;
Regs run(const Program& p,Regs r,bool active=true){
 const uint32_t memory[]={0xbf800000,0xbf800000,0,0x3f800000,0x40400000,0xbf800000,0,0x3f800000};
 for(const auto& x:p.blocks[0].instructions){if(!active)continue;
 if(x.op==Opcode::MoveU32)r[x.dst.reg.index]=r[x.src[0].reg.index];
 else {auto a=r[x.src[0].reg.index];if(x.src_count==2)a+=r[x.src[1].reg.index];
 auto dword=(uint64_t(a)+x.memory.offset)/4;r[x.dst.reg.index]=dword<8?memory[dword]:0;}}
 return r;
}
int main(){using Lsx4::Ps5Desktop::PreserveGen5ParallelBufferLoads;
 for(unsigned n:{2u,3u,4u})for(unsigned src=0;src<n;++src){
  auto p=make(n,src);auto before=p;Regs r{};r[src]=16;
  auto changed=PreserveGen5ParallelBufferLoads(p);
  assert(changed==(src+1<n));
  auto out=run(p,r);assert(out[0]==0x40400000 && out[1]==0xbf800000);
  if(n>2)assert(out[2]==0);if(n>3)assert(out[3]==0x3f800000);
  assert(run(p,r,false)==r); // inactive lanes keep every architectural register
  assert(PreserveGen5ParallelBufferLoads(p)==0); // idempotent
  if(changed){assert(p.blocks[0].instructions.size()==2*n);
   for(unsigned i=0;i<n;++i){const auto& x=p.blocks[0].instructions[i];
    assert(x.memory==before.blocks[0].instructions[i].memory);
    assert(x.src[0]==before.blocks[0].instructions[i].src[0]);
    assert(x.dst.reg.index>=256);}}
 }
 auto p=make(4,0,true);Regs r{};r[0]=8;r[1]=8;
 assert(PreserveGen5ParallelBufferLoads(p)==1);auto out=run(p,r);
 assert(out[0]==0x40400000 && out[1]==0xbf800000 && out[3]==0x3f800000);
 // The captured x4 failure: component zero used to corrupt vaddr for y/z/w.
 p=make(4);r={};auto broken=run(p,r);assert(broken[1]==0 && broken[3]==0);
 assert(PreserveGen5ParallelBufferLoads(p)==1);out=run(p,r);
 assert(out[0]==0xbf800000 && out[1]==0xbf800000 && out[3]==0x3f800000);
 // Non-overlap, singleton, stores, incomplete and mixed-PC groups stay byte-identical.
 for(unsigned mode=0;mode<6;++mode){p=make(4,mode==0?9:0);
  if(mode==1)p.blocks[0].instructions.resize(1);
  if(mode==2)p.blocks[0].instructions[1].op=Opcode::BufferStoreDword;
  if(mode==3)p.blocks[0].instructions[2].pc=104;
  if(mode==4)p.blocks[0].instructions[1].src[0]=reg(9);
  if(mode==5)p.blocks[0].instructions[1].dst=reg(0);
  auto before=p.blocks[0].instructions;assert(PreserveGen5ParallelBufferLoads(p)==0);
  assert(p.blocks[0].instructions==before);
 }
}
''')

    def test_only_ps5_wrapper_reemits_before_normalization(self):
        text = (ROOT / 'src/executor/ps5_desktop/gen5_compute_recompiler.cpp').read_text()
        start = text.index('PreserveGen5ParallelBufferLoads(result.program)')
        self.assertGreater(start, text.index('ShaderRecompiler::TryRecompile('))
        self.assertLess(start, text.index('NormalizeGen5SharedLoopContinues('))
        self.assertIn('result.program, result.resources, options.vertex_input_info', text[start:])

        analysis = (GEN5 / 'spirvEmitter/spirvEmitterAnalysis.cpp').read_text()
        self.assertIn('return std::min(max_end, 256u);', analysis)


if __name__ == '__main__':
    unittest.main()
