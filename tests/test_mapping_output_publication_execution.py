"""Mapping output stores can fault; execute the production publication tails."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]


class MappingOutputPublication(unittest.TestCase):
    def test_output_store_is_after_mapping_and_outside_locks(self):
        text = (ROOT / 'funnel-arm/src/core/memory.cpp').read_text()
        map_body = text.split('s32 MemoryManager::MapMemory(', 1)[1].split(
            's32 MemoryManager::MapFile(', 1)[0]
        file_body = text.split('s32 MemoryManager::MapFile(', 1)[1].split(
            's32 MemoryManager::PoolDecommit(', 1)[0]
        map_tail = map_body[map_body.index('    const MemoryProt mapped_prot'):]
        file_tail = file_body[file_body.index('    impl.MapFile(mapped_addr'):]
        source = r'''
#include <bit>
#include <cassert>
#include <cstdint>
#include <mutex>
using u32=uint32_t; using u64=uint64_t;
enum class VMAType {Direct,Flexible,Reserved,PoolReserved};
using MemoryProt=int;
constexpr int ORBIS_OK=0;
namespace Common::ElfInfo {constexpr int FW_20=20;}
struct Lock {bool held=false; void lock(){assert(!held);held=true;}
 void unlock(){assert(held);held=false;}};
struct Fixture {
 Lock topology, metadata; int maps=0, registrations=0, publications=0;
 struct Output {Fixture* f; void operator=(void* value){
  // Model a write fault which needs a GPU snapshot. It must not observe
  // either mapping lock held, and all mapping side effects must be complete.
  assert(!f->topology.held && !f->metadata.held);
  assert(f->maps==f->expectedMaps && f->registrations==f->expectedRegs);
  assert(value==reinterpret_cast<void*>(0x10000)); ++f->publications;
 }} output{this};
 int expectedMaps=0, expectedRegs=0;
 struct Impl {Fixture* f; void Map(u64,u64,u64,bool){assert(f->topology.held);++f->maps;}
  void MapFile(u64,u64,u64,u32,u64){assert(f->topology.held && f->metadata.held);++f->maps;}
 } impl{this};
 struct VMA {MemoryProt prot=3;VMAType type;} new_vma;
 int vma_map=0,new_vma_handle=0,sdk_version=20; void* rasterizer=this;
 void MergeAdjacent(int,int){assert(metadata.held);}
 bool IsValidGpuMapping(u64,u64){return true;}
 void MapRasterizerMemory(void*,u64,u64,MemoryProt){
  assert(topology.held && !metadata.held);++registrations;}
 int map(VMAType type){
  new_vma.type=type; std::unique_lock lk{topology}; std::unique_lock lk2{metadata};
  u64 mapped_addr=0x10000,size=4096,phys_addr=0; bool is_exec=false;
  auto* out_addr=&output;
  expectedMaps=type==VMAType::Direct || type==VMAType::Flexible ? 1:0;
  expectedRegs=expectedMaps;
  // Flexible backing has already been installed before the production tail.
  if(type==VMAType::Flexible) ++maps;
''' + map_tail + r'''
 int file(){
  std::unique_lock lk{topology};std::unique_lock lk2{metadata};
  u64 mapped_addr=0x10000,size=4096,phys_addr=0,handle=0;MemoryProt prot=3;
  auto* out_addr=&output;expectedMaps=1;expectedRegs=0;
''' + file_tail + r'''
};
int main(){
 for(auto type:{VMAType::Direct,VMAType::Flexible,VMAType::Reserved,VMAType::PoolReserved}){
  Fixture f;assert(f.map(type)==0);assert(f.publications==1);
 }
 Fixture f;assert(f.file()==0);assert(f.publications==1);
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-map-output-') as directory:
            cpp, exe = Path(directory) / 'test.cpp', Path(directory) / 'test.exe'
            cpp.write_text(source)
            args = [str(cpp), f'/Fe:{exe}'] if msvc else [str(cpp), '-o', str(exe)]
            built = subprocess.run(compiler + args, cwd=directory, env=env,
                                   capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stdout + built.stderr)
            run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


if __name__ == '__main__':
    unittest.main()
