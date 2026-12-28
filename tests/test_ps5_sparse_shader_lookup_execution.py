"""Execute real candidate indexing and reject deliberate unsampled collisions."""
from pathlib import Path
import unittest
from tests import test_ps5_shader_program_borrow_execution as support

ROOT = Path(__file__).resolve().parents[1]


class SparseShaderLookup(support.ShaderProgramBorrow):
    def test_actual_cache_collision_never_substitutes_shader_or_resources(self):
        self.execute(self.cache_fixture() + r'''
int main() {
 Fixture f;std::vector<uint32_t> code(32768);
 for(unsigned i=0;i<code.size();++i)code[i]=i*7919+17;
 f.request.code=code;f.request.sparse_shader_lookup=true;
 const auto key=Gen5ShaderReuseKey(f.request);
 const auto hash=Gen5SparseShaderLookupHash(key,code);
 f.cache.Insert(f.request,f.original,1024);
 auto find=[&](bool expected) {
  Result r;unsigned lds=91;Gen5ShaderReuseCache::BorrowedProgram b;
  assert(f.cache.Find(f.request,r,lds,b)==expected);
  if(expected)assert(b&&lds==1024&&r.resources.word==f.memory.word&&
                     r.resources.dynamic==f.request.user_data[0]);
  else assert(!b&&lds==91);
 };
 find(true);
 // Every position except16 samples collides, but the complete code comparison
 // still rejects it. Exercise front/tail/interior and a high-bit-only mutation.
 for(unsigned at : {1u,2u,31u,16383u,32766u}) {
  code[at]^=0x80000000u;
  assert(Gen5SparseShaderLookupHash(key,code)==hash);find(false);
  code[at]^=0x80000000u;find(true);
 }
 // Same sparse bucket can contain two genuinely different compilations.
 code[1]^=0x80000000u;f.original.spirv[1]=999;
 f.cache.Insert(f.request,f.original,1024);find(true);
 code[1]^=0x80000000u;
 {
  Result r;unsigned lds{};Gen5ShaderReuseCache::BorrowedProgram b;
  assert(f.cache.Find(f.request,r,lds,b)&&r.spirv[1]==123);
 }
 // Fresh user data + memory reads, not the old materialized descriptor values.
 for(unsigned i=0;i<64;++i){f.memory.word=0x90000|i;f.request.user_data[0]=i;find(true);}
 f.memory.allowed=false;find(false);f.memory.allowed=true;
 f.memory.word=0x80000;find(false);f.memory.word=0x90001;
 ++f.request.wave_size;find(false);--f.request.wave_size;
 f.request.disable_shader_reuse=true;find(false);
}
''')

    def test_hash_empty_short_and_admitted_maximum_boundaries(self):
        header = ROOT/'src/executor/ps5_desktop/gen5_shader_reuse_key.h'
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+header.as_posix()+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 for(unsigned size : {0u,1u,15u,16u,17u,4096u,32768u}) {
  std::vector<uint32_t> code(size,123);std::vector<uint64_t> key{7,8,9};
  auto h=Gen5SparseShaderLookupHash(key,code);
  assert(Gen5SparseShaderLookupHash(key,code)==h);
  if(size){++code.back();assert(Gen5SparseShaderLookupHash(key,code)!=h);}
 }
}
''')

    def test_default_off_title_scoped_and_both_stages_wired(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        self.assertIn('"diag-ps5-sparse-shader-lookup-scoped"',source)
        self.assertIn('value = ShaderDependencyBatchSelected() &&',source)
        self.assertEqual(source.count('GpuGuestMemoryContext::SparseShaderLookupSelected();'),2)
        request=(ROOT/'src/executor/ps5_desktop/gen5_compute_recompiler.h').read_text()
        self.assertIn('bool sparse_shader_lookup{};',request)


if __name__=='__main__':unittest.main()
