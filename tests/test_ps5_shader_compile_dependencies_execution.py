"""Actual shader input dependencies, stale SRT admission and bounded cache reuse."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]

class ShaderDependencies(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_exact_code_nested_reads_permissions_and_bounds(self):
        header = (ROOT/'src/executor/ps5_desktop/shader_compile_dependencies.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <array>
#include <cassert>
#include <unordered_map>
using namespace Lsx4::Ps5Desktop;
struct Memory {
 std::unordered_map<uint64_t,uint32_t> words{{16,32},{32,47}};
 bool allowed=true; unsigned reads=0;
 static bool Read(void* p,uint64_t a,uint32_t* out){
  auto& m=*static_cast<Memory*>(p);++m.reads;
  if(!m.allowed||!m.words.contains(a))return false;
  *out=m.words.at(a);return true;
 }
};
int main(){
 Memory m;std::array<uint32_t,3> code{1,2,3};ShaderCompileDependencies d;
 d.SetCode(code);ShaderCompileDependencies::Capture c{d,Memory::Read,&m};uint32_t v=0;
 assert(c.Read(&c,16,&v)&&v==32);assert(c.Read(&c,v,&v)&&v==47);
 assert(c.Read(&c,32,&v)&&d.Size()==2); // deduplicates identical reads
 assert(d.Matches(code,Memory::Read,&m));
 // Same top-level pointer, changed nested descriptor: must miss.
 m.words[32]=48;assert(!d.Matches(code,Memory::Read,&m));
 m.words[32]=47;m.words[64]=99;assert(d.Matches(code,Memory::Read,&m));
 m.allowed=false;assert(!d.Matches(code,Memory::Read,&m));m.allowed=true;
 code[0]=4;assert(!d.Matches(code,Memory::Read,&m));code[0]=1;
 m.words.erase(32);assert(!d.Matches(code,Memory::Read,&m));m.words[32]=47;
 auto old=d; m.words[32]=48;assert(c.Read(&c,32,&v)&&!d.Complete());
 m.words[32]=47;assert(!d.Matches(code,Memory::Read,&m)&&old.Matches(code,Memory::Read,&m));
 ShaderCompileDependencies fail;fail.SetCode(code);
 ShaderCompileDependencies::Capture f{fail,Memory::Read,&m};v=123;
 assert(!f.Read(&f,999,&v)&&v==123&&!fail.Matches(code,Memory::Read,&m));
 ShaderCompileDependencies empty;empty.SetCode(code);assert(empty.Matches(code,Memory::Read,&m));
 assert(!empty.Matches({},Memory::Read,&m)&&!empty.Matches(code,nullptr,&m));
 ShaderCompileDependencies bounded;bounded.SetCode(code);
 ShaderCompileDependencies::Capture b{bounded,Memory::Read,&m};
 for(unsigned i=0;i<=ShaderCompileDependencies::MaxWords;++i){
  m.words[0x10000+i]=i;assert(b.Read(&b,0x10000+i,&v)&&v==i);
 }
 assert(bounded.Size()==ShaderCompileDependencies::MaxWords&&!bounded.Complete());
 assert(!bounded.Matches(code,Memory::Read,&m));
}
''')

    def test_both_consumers_keep_gpu_admission_and_compute_evicts(self):
        source = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        self.assertEqual(source.count('ShaderCompileDependencies::Capture captured_reads{'), 2)
        self.assertEqual(source.count('dependencies.Matches(shader_code,'), 2)
        self.assertIn('gen5_cache.Insert(kernel_key, entry)', source)
        self.assertNotIn('gen5_cache.size() <= 256u', source)
        self.assertIn('std::shared_ptr<CachedGen5Kernel>, 256> gen5_cache', source)
        for block in source.split('ShaderCompileDependencies::Capture captured_reads{')[1:]:
            self.assertIn('&GpuGuestMemoryContext::ReadDword, &compile_memory', block[:160])

if __name__ == '__main__': unittest.main()
