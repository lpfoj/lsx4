"""Exact static key and fail-closed runtime rematerialization integration."""
from pathlib import Path
import re
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class ShaderReuse(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_exact_key_separates_runtime_and_compile_inputs(self):
        header = ROOT / 'src/executor/ps5_desktop/gen5_shader_reuse_key.h'
        self.execute('#include "' + header.as_posix() + '"\n' + r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main() {
 Gen5ComputeCompileRequest a;
 const auto key=Gen5ShaderReuseKey(a);
 auto different=[&](auto change){auto b=a;change(b);assert(Gen5ShaderReuseKey(b)!=key);};
 for(unsigned i=0;i<64;++i){auto b=a;b.user_data[i]=i+1;assert(Gen5ShaderReuseKey(b)==key);}
 different([](auto& b){b.shader_address=1;});
 for(unsigned i=0;i<3;++i){
  different([&](auto& b){++b.local_size[i];});
  different([&](auto& b){b.compute_group_id[i]=true;});
  different([&](auto& b){++b.dispatch_threads[i];});
 }
 for(unsigned i=0;i<32;++i)different([&](auto& b){++b.pixel_interpolator_settings[i];});
 for(unsigned i=0;i<8;++i){
  different([&](auto& b){++b.pixel_target_output_mode[i];});
  different([&](auto& b){++b.pixel_target_export_mapping[i];});
 }
 different([](auto& b){b.shader_trap_enabled=false;});
 different([](auto& b){b.shader_trap_enabled=true;});
 different([](auto& b){++b.wave_size;});
 different([](auto& b){++b.user_data_base;});
 different([](auto& b){++b.user_data_count;});
 different([](auto& b){++b.descriptor_set;});
 different([](auto& b){++b.compute_lds_dwords;});
 different([](auto& b){b.stage=Gen5ShaderStage::Pixel;});
 different([](auto& b){b.vertex_fetch.attributes.push_back({});});
 a.vertex_fetch.attributes.push_back({}); const auto vertex=Gen5ShaderReuseKey(a);
 for(unsigned i=0;i<4;++i){auto b=a;++b.vertex_fetch.attributes[0].descriptor[i];assert(Gen5ShaderReuseKey(b)!=vertex);}
 // Only an embedded vertex input's allocation address is dynamic. This must
 // not mask stride/count/format/swizzle changes or touch the actual binding.
 a.stage=Gen5ShaderStage::Vertex; a.vertex_fetch.embedded=true;
 a.vertex_fetch.attributes[0].descriptor={0x12345678u,0x00100030u,128u,0x0001efacu};
 const auto embedded=Gen5ShaderReuseKey(a);
 auto moved=a;
 moved.vertex_fetch.attributes[0].descriptor[0]=0xfedcba98u;
 moved.vertex_fetch.attributes[0].descriptor[1]^=0xabcd;
 assert(Gen5ShaderReuseKey(moved)==embedded);
 assert(moved.vertex_fetch.attributes[0].descriptor[0]==0xfedcba98u);
 for(unsigned bit=16;bit<32;++bit) {
  auto b=a;b.vertex_fetch.attributes[0].descriptor[1]^=1u<<bit;
  assert(Gen5ShaderReuseKey(b)!=embedded);
 }
 for(unsigned word:{2u,3u}) for(unsigned bit=0;bit<32;++bit) {
  auto b=a;b.vertex_fetch.attributes[0].descriptor[word]^=1u<<bit;
  assert(Gen5ShaderReuseKey(b)!=embedded);
 }
 for(auto stage:{Gen5ShaderStage::Pixel,Gen5ShaderStage::Compute}) {
  auto b=a;b.stage=stage;auto c=b;++c.vertex_fetch.attributes[0].descriptor[0];
  assert(Gen5ShaderReuseKey(b)!=Gen5ShaderReuseKey(c));
 }
}
''')

    def test_all_request_fields_have_explicit_policy(self):
        header = (ROOT / 'src/executor/ps5_desktop/gen5_compute_recompiler.h').read_text()
        request = execution.block(header, 'struct Gen5ComputeCompileRequest {')
        declarations = request[request.index('{')+1:request.rindex('}')]
        declarations = re.sub(r'//[^\n]*', '', declarations)
        declarations = re.sub(r'^\s*#.*$', '', declarations, flags=re.M)
        declarations = re.sub(r'\{[^{}]*\}', '', declarations)
        names = {re.search(r'(\w+)\s*$', item.strip()).group(1)
                 for item in declarations.split(';') if item.strip()}
        key = (ROOT / 'src/executor/ps5_desktop/gen5_shader_reuse_key.h').read_text()
        explicit = set(re.findall(r'\br\.(\w+)', key))
        runtime = {'code', 'user_data', 'read_memory', 'read_memory_context',
                   'rejected_loop_spirv', 'disable_shader_reuse',
                   'shader_read_epoch_context', 'begin_shader_read_epoch', 'end_shader_read_epoch',
                   'sparse_shader_lookup', 'audit_shader_reuse',
                   'immutable_spirv_output', 'immutable_code_output'}
        self.assertEqual(names, explicit | runtime)
        source = (ROOT / 'src/executor/ps5_desktop/gen5_compute_recompiler.cpp').read_text()
        cache = execution.block(source, 'class Gen5ShaderReuseCache {')
        self.assertIn('std::equal(entry.code.begin(), entry.code.begin() + compared_words, request.code.begin())', cache)
        self.assertIn('runtime.read_memory = request.read_memory', cache)
        self.assertIn('runtime.userdata = request.read_memory_context', cache)
        self.assertLess(cache.index('IR::MaterializeResources('), cache.index('result.program ='))
        self.assertLess(cache.index('IR::ValidateResourceSpecialization('), cache.index('result.program ='))
        self.assertIn('result.resources = std::move(resources)', cache)
        self.assertIn('index.equal_range(hash)', cache)
        self.assertIn('entries.size() > kMaxEntries || bytes > kMaxBytes', cache)
        self.assertIn('>= kMaxSpecializations', cache)
        self.assertNotIn('result.resources = at->compiled.resources', cache)
        self.assertIn('program_info->vertex_fetch = request.vertex_fetch;', source)

        emitter = ROOT / 'third_party/gen5_shader_translator/src/graphics/shader/recompiler/spirvEmitter'
        uses = [line.strip() for path in emitter.glob('*.cpp') for line in path.read_text().splitlines()
                if 'state.resources.' in line]
        self.assertEqual(uses, ['if (inst.memory.resource >= state.resources.addresses.size() ||'])



        vertex_uses = [line.strip() for path in emitter.glob('*.cpp')
                       for line in path.read_text().splitlines()
                       if 'vertex_input_info->resources[' in line]
        self.assertEqual(vertex_uses, ['switch (state.vertex_input_info->resources[location].Format()) {'])

if __name__ == '__main__':
    unittest.main()
