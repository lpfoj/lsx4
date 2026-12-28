"""Execute the real reuse cache: immutable IR lease, fresh resources, PS4 control."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/executor/ps5_desktop/gen5_compute_recompiler.cpp'


class ShaderProgramBorrow(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def cache_fixture(self, ps5=True):
        cache = execution.block(SOURCE.read_text(), 'class Gen5ShaderReuseCache {') + ';'
        header = ROOT / 'src/executor/ps5_desktop/gen5_shader_reuse_key.h'
        return ('#define LSX4_PS5_DESKTOP_PATH 1\n' if ps5 else '') + (
            '#include "' + header.as_posix() + '"\n' +
            '#include "' + (header.parent/'gen5_pinned_cache_budget.h').as_posix() + '"\n') + r'''
#include <cassert>
#include <atomic>
#include <chrono>
#include <future>
#include <list>
#include <mutex>
#include <string>
#include <thread>
#include <unordered_map>
#include <vector>
namespace Libs::Graphics::ShaderRecompiler {
namespace IR {
struct Program {
 struct Block {std::vector<unsigned> instructions;};
 struct Provenance {std::vector<unsigned> values;};
 struct Srt {std::vector<unsigned> reads{1},dynamic_reads;} srt;
 std::vector<Block> blocks;
 Provenance provenance;
 unsigned specialization=9;
 inline static std::atomic<unsigned> copies{};
 Program()=default;
 Program(const Program& p):blocks(p.blocks),provenance(p.provenance),specialization(p.specialization){++copies;}
 Program& operator=(const Program& p){blocks=p.blocks;provenance=p.provenance;specialization=p.specialization;++copies;return *this;}
};
struct SrtRuntime {
 std::span<const uint32_t> user_data;
 uint64_t shader_base{};
 Lsx4::Ps5Desktop::Gen5ReadMemory read_memory{};
 void* userdata{};
};
struct ResourceSnapshot {unsigned word{},dynamic{};};
bool MaterializeResources(const Program&,const SrtRuntime& rt,ResourceSnapshot& out,std::string*){
 out.dynamic=rt.user_data.empty()?0:rt.user_data[0];
 return rt.read_memory && rt.read_memory(rt.userdata,rt.shader_base,&out.word);
}
bool ValidateResourceSpecialization(const Program& p,const ResourceSnapshot& r,std::string*){
 return (r.word>>16)==p.specialization;
}
}
struct CompileResult {IR::Program program;std::vector<uint32_t>spirv;IR::ResourceSnapshot resources;};
}
using namespace Lsx4::Ps5Desktop;
using Result=Libs::Graphics::ShaderRecompiler::CompileResult;
using Program=Libs::Graphics::ShaderRecompiler::IR::Program;
struct Memory {unsigned word=0x90001,reads{};bool allowed=true;};
bool read(void* context,uint64_t address,uint32_t* output){
 assert(address==0x123400);auto& m=*static_cast<Memory*>(context);++m.reads;
 if(!m.allowed)return false;*output=m.word;return true;
}
''' + cache + r'''
struct Fixture {
 Gen5ShaderReuseCache cache;Memory memory;Result original;
 std::array<uint32_t,4>code{1,2,3,4};Gen5ComputeCompileRequest request;
 Fixture(){
  request.shader_address=0x123400;request.code=code;request.user_data_count=1;
  request.read_memory=read;request.read_memory_context=&memory;
  original.program.blocks.resize(128);
  for(auto& b:original.program.blocks)b.instructions.resize(64,0xa55a);
  original.program.provenance.values.resize(8192,0x1234);
  original.spirv={0x7230203,123,456};
  cache.Insert(request,original,1024);Program::copies=0;
 }
};
'''

    def test_actual_ps5_cache_no_ir_clone_but_every_resource_fresh(self):
        self.execute(self.cache_fixture() + r'''
int main(){Fixture f;
 for(unsigned i=0;i<500;++i){
  f.request.user_data[0]=i;f.memory.word=0x90000|i;
  Result result;unsigned lds{};Gen5ShaderReuseCache::BorrowedProgram borrowed;
  assert(f.cache.Find(f.request,result,lds,borrowed));assert(borrowed);
  assert(result.program.blocks.empty()&&result.program.provenance.values.empty());
  assert(borrowed.Get().blocks[127].instructions[63]==0xa55a);
  assert(borrowed.Get().provenance.values.back()==0x1234);
  assert(result.resources.word==f.memory.word&&result.resources.dynamic==i);
  assert(result.spirv==f.original.spirv&&lds==1024);
  assert(!f.cache.Find(f.request,result,lds,borrowed)); // no recursive-lock deadlock
 }
 assert(Program::copies==0&&f.memory.reads==500);
 auto refused=[&]{Result result;unsigned lds=17;Gen5ShaderReuseCache::BorrowedProgram b;
  assert(!f.cache.Find(f.request,result,lds,b));assert(!b&&lds==17);};
 f.memory.allowed=false;refused();f.memory.allowed=true;
 f.memory.word=0x80000;refused();f.memory.word=0x90000;
 f.request.disable_shader_reuse=true;refused();f.request.disable_shader_reuse=false;
 ++f.code[2];refused();--f.code[2];++f.request.wave_size;refused();--f.request.wave_size;
 Result result;unsigned lds{};Gen5ShaderReuseCache::BorrowedProgram b;
 assert(f.cache.Find(f.request,result,lds,b));assert(Program::copies==0);
}
''')

    def test_actual_cache_owner_pinned_against_concurrent_replacement(self):
        self.execute(self.cache_fixture() + r'''
int main(){Fixture f;std::future<void>writer;
 std::atomic<bool>started=false,finished=false;
 {
  Result result;unsigned lds{};Gen5ShaderReuseCache::BorrowedProgram borrowed;
  assert(f.cache.Find(f.request,result,lds,borrowed));
  writer=std::async(std::launch::async,[&]{started=true;
   for(unsigned i=0;i<10;++i)f.cache.Insert(f.request,f.original,2048);
   finished=true;
  });
  while(!started.load())std::this_thread::yield();
  assert(writer.wait_for(std::chrono::milliseconds(30))==std::future_status::timeout);
  assert(!finished&&borrowed.Get().blocks[0].instructions[0]==0xa55a);
 }
 assert(writer.wait_for(std::chrono::seconds(3))==std::future_status::ready);
 writer.get();assert(finished);
 Result r;unsigned lds{};Gen5ShaderReuseCache::BorrowedProgram b;
 assert(f.cache.Find(f.request,r,lds,b));assert(lds==2048);
}
''')

    def test_non_ps5_control_keeps_original_owning_copy(self):
        self.execute(self.cache_fixture(False) + r'''
int main(){Fixture f;
 for(unsigned i=0;i<20;++i){Result result;unsigned lds{};
  assert(f.cache.Find(f.request,result,lds));
  assert(result.program.blocks[127].instructions[63]==0xa55a);
  assert(result.resources.word==f.memory.word&&lds==1024);
 }
 assert(Program::copies==20&&f.memory.reads==20);
}
''')

    def test_binding_extraction_only_reads_leased_program(self):
        source = SOURCE.read_text()
        function = execution.block(source, 'bool TryCompileGen5Compute(')
        start = function.index('    if (program_info != nullptr) {')
        bindings = function[start:]
        self.assertNotIn('result.program', bindings)
        self.assertNotIn('borrowed_program.Get()', bindings)
        self.assertIn('const auto& resolved_program = borrowed_program ? borrowed_program.Get() : result.program;', function)
        self.assertIn('#define LSX4_GEN5_BINDING_PROGRAM result.program', function)
        self.assertIn('#undef LSX4_GEN5_BINDING_PROGRAM', function)
        self.assertIn('program_info->vertex_fetch = request.vertex_fetch;', bindings)
        self.assertIn('result.resources.flattened_srt', bindings)
        self.assertIn('result.resources.buffers[index]', bindings)
        self.assertIn('result.resources.images[index]', bindings)
        self.assertIn('result.resources.samplers[index]', bindings)
        self.assertIn('result.resources.addresses[index]', bindings)


if __name__ == '__main__':
    unittest.main()
