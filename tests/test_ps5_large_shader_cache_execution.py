"""Compiler-sized shader cache with exact code/descriptor validation."""
import unittest
import hashlib
from tests import test_ps5_shader_program_borrow_execution as borrow
from tests import test_ps5_gpu_content_ps4_isolation_execution as isolation


class LargeShaderCache(unittest.TestCase):
    execute=borrow.ShaderProgramBorrow.execute

    def test_non_ps5_translation_unit_tokens_and_original_limits_unchanged(self):
        original=borrow.ROOT.parent/'tlou-gold-vivo-20261006/native-candidates/sons-async-submission-r2-20261020/source-frozen/src/executor/ps5_desktop/gen5_compute_recompiler.cpp'
        raw=original.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),
                         '4b93e9fe8910f92b0f746546598fab4ed3de823f2dc5e39049304dc7efe6268d')
        compare=isolation.GpuContentPs4Isolation().preprocess
        self.assertEqual(compare(raw.decode()),compare(borrow.SOURCE.read_text()))

    def test_ps4_control_still_refuses_an_8192_word_compile_window(self):
        self.execute(borrow.ShaderProgramBorrow().cache_fixture(False)+r'''
int main(){Fixture f;std::vector<uint32_t>code(8192,0xbf800000);f.request.code=code;
 f.cache.Insert(f.request,f.original,1024);
 Result result;unsigned lds{};assert(!f.cache.Find(f.request,result,lds));
}
''')

    def test_compiler_sized_windows_reuse_exact_code_with_fresh_dynamic_resources(self):
        self.execute(borrow.ShaderProgramBorrow().cache_fixture()+r'''
int main(){for(unsigned size:{4096u,4097u,8192u,32768u}){
 Fixture f;std::vector<uint32_t>code(size,0xbf800000);f.request.code=code;
 f.cache.Insert(f.request,f.original,1024);
 for(unsigned frame=0;frame<16;++frame){
  f.request.user_data[0]=frame;f.memory.word=0x90000|frame;
  Result result;unsigned lds{};Gen5ShaderReuseCache::BorrowedProgram owner;
  assert(f.cache.Find(f.request,result,lds,owner));
  assert(owner&&lds==1024&&result.resources.dynamic==frame&&result.resources.word==f.memory.word);
 }
 ++code[size/2];Result r;unsigned lds{};Gen5ShaderReuseCache::BorrowedProgram b;
 assert(!f.cache.Find(f.request,r,lds,b));
 --code[size/2];f.memory.word=0x80000;assert(!f.cache.Find(f.request,r,lds,b));
}}
''')

    def test_larger_than_compiler_or_existing_ir_bounds_remains_refused(self):
        self.execute(borrow.ShaderProgramBorrow().cache_fixture()+r'''
int main(){for(unsigned scenario=0;scenario<4;++scenario){
 Fixture f;std::vector<uint32_t>code(scenario?8192:32769,0xbf800000);f.request.code=code;
 if(scenario==1)f.original.program.blocks.resize(4097);
 if(scenario==2)f.original.program.provenance.values.resize(65537);
 if(scenario==3)f.original.program.blocks[0].instructions.resize(16385);
 f.cache.Insert(f.request,f.original,1024);
 Result r;unsigned lds{};Gen5ShaderReuseCache::BorrowedProgram b;
 assert(!f.cache.Find(f.request,r,lds,b));
}}
''')


if __name__=='__main__':unittest.main()
