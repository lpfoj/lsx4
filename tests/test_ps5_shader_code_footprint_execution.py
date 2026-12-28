"""Actual code certificate/cache: every instruction/literal byte, no indirect trim."""
from pathlib import Path
import re
import unittest
from tests import test_ps5_shader_program_borrow_execution as support

ROOT = Path(__file__).resolve().parents[1]
EXTERNAL = ROOT / 'third_party/gen5_shader_translator/src/graphics/shader/recompiler'


class ShaderCodeFootprint(support.ShaderProgramBorrow):
    def test_contiguous_decoded_extent_includes_literals_and_branches(self):
        header = ROOT / 'src/executor/ps5_desktop/gen5_shader_code_footprint.h'
        self.execute('#include "' + header.as_posix() + '"\n' + r'''
#include <array>
#include <cassert>
using namespace Lsx4::Ps5Desktop;
struct I {unsigned pc,word_count,branch_target,kind;};
int main(){
 std::array<I,4> i{{{0,2,0,0},{8,1,16,1},{12,1,0,0},{16,1,0,2}}};
 auto proof=[&](unsigned words=4096){return Gen5DecodedShaderFootprint(words,std::span<const I>{i},
  [](auto x){return x.kind==3;},[](auto x){return x.kind==1;},[](auto x){return x.kind==2;});};
 assert(proof()==5); // 2-word instruction includes its literal, forward branch retained
 i[0].word_count=1;assert(proof()==0);i[0].word_count=2;
 i[1].branch_target=20;assert(proof()==0);i[1].branch_target=15;assert(proof()==0);
 i[1].branch_target=0;assert(proof()==5); // valid backward branch
 i[2].kind=3;assert(proof()==0);i[2].kind=0; // indirect/table: complete-window fallback
 i[3].kind=0;assert(proof()==0);i[3].kind=2;
 i[3].word_count=0;assert(proof()==0);i[3].word_count=1;
 assert(proof(4)==0&&proof(32769)==0&&proof(5)==5);
}
''')

    def test_actual_cache_prefix_is_exact_and_runtime_resources_stay_fresh(self):
        self.execute(self.cache_fixture() + r'''
int main(){Fixture f;
 f.request.stage=Gen5ShaderStage::Vertex;f.request.certified_vertex_program_identity=true;
 // A cold, production-decoder certificate is supplied by the compiler caller.
 f.cache.Insert(f.request,f.original,1024,false,2);
 auto find=[&](bool wanted){Result r;unsigned lds{};Gen5ShaderReuseCache::BorrowedProgram b;
  assert(f.cache.Find(f.request,r,lds,b)==wanted);
  if(wanted){assert(b&&r.resources.word==f.memory.word&&r.resources.dynamic==f.request.user_data[0]);}
 };
 find(true);f.code[3]=99;f.request.user_data[0]=71;f.memory.word=0x90032;find(true);
 ++f.code[1];find(false);--f.code[1];find(true); // every used instruction/literal byte checked
 f.memory.allowed=false;find(false);f.memory.allowed=true;
 f.memory.word=0x80000;find(false);f.memory.word=0x90032;
 // No certificate, invalid extent and disabled policy all preserve FULL code.
 f.request.wave_size=32;f.cache.Insert(f.request,f.original,1024,false,0);
 f.code[3]=100;find(false);
 f.request.wave_size=64;f.cache.Insert(f.request,f.original,1024,false,9999);
 f.request.certified_vertex_program_identity=false;find(false);
}
''')

    def test_selected_vertex_extent_is_dynamic_but_all_other_bits_are_preserved(self):
        header = ROOT / 'src/executor/ps5_desktop/gen5_shader_reuse_key.h'
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "' + header.as_posix() + '"\n' + r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){Gen5ComputeCompileRequest r;r.stage=Gen5ShaderStage::Vertex;
 r.certified_vertex_program_identity=true;r.vertex_fetch.embedded=true;
 r.vertex_fetch.attributes.push_back({{0x1234,0x00180006,19,0x0004a3ac},0,9,4,0});
 const auto key=Gen5ShaderReuseKey(r);r.vertex_fetch.attributes[0].descriptor[2]=17;
 assert(Gen5ShaderReuseKey(r)==key&&r.vertex_fetch.attributes[0].descriptor[2]==17);
 for(unsigned word:{1u,3u})for(unsigned bit=(word==1?16:0);bit<32;++bit){
  auto c=r;c.vertex_fetch.attributes[0].descriptor[word]^=1u<<bit;assert(Gen5ShaderReuseKey(c)!=key);}
 r.certified_vertex_program_identity=false;assert(Gen5ShaderReuseKey(r)!=key);
 for(auto stage:{Gen5ShaderStage::Pixel,Gen5ShaderStage::Compute}){
  r.stage=stage;r.certified_vertex_program_identity=true;auto c=r;++c.vertex_fetch.attributes[0].descriptor[2];
  assert(Gen5ShaderReuseKey(c)!=Gen5ShaderReuseKey(r));}
}
''')

    def test_upstream_decoder_and_cfg_read_contract_has_not_expanded(self):

        uses = [(p.name, line.strip()) for p in EXTERNAL.rglob('*.cpp')
                for line in p.read_text().splitlines() if re.search(r'\b(?:decoded|program)\.code\b', line)]
        self.assertEqual(uses, [
            ('ShaderCFG.cpp', 'if ((table_pc & 3u) != 0 || table_word + entry_count * 2u > program.code.size()) {'),
            ('ShaderCFG.cpp', 'const uint32_t low  = program.code[table_word + i * 2u];'),
            ('ShaderCFG.cpp', 'const uint32_t high = program.code[table_word + i * 2u + 1u];'),
            ('ShaderDecoder.cpp', 'program.code = code;')])
        cfg = (EXTERNAL / 'ShaderCFG.cpp').read_text()
        table = support.execution.block(cfg, 'bool ResolveSetpcJumpTable(')
        self.assertIn('setpc.opcode != Opcode::SSetpcB64', table)
        decoder = (EXTERNAL / 'ShaderDecoder.cpp').read_text()
        branch = support.execution.block(decoder, 'bool IsControlFlowBranch(')
        self.assertEqual(re.findall(r'case Opcode::(\w+)', branch),
            ['SBranch','SCbranchScc0','SCbranchScc1','SCbranchVccz','SCbranchVccnz','SCbranchExecz','SCbranchExecnz'])
        source = support.SOURCE.read_text()
        self.assertIn('Decoder::DecodeProgram(request.code, decoded, nullptr)', source)
        self.assertIn('i.opcode == Decoder::Opcode::SSetpcB64', source)
        self.assertIn('if (!specialized) continue;', source)


if __name__ == '__main__':
    unittest.main()
