"""Execute the real VMA naming method with missing/host-only/gapped stacks."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]


def method(text, signature):
    start = text.index(signature)
    opening = text.index('{', start)
    depth = 1
    end = opening + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


class VirtualRangeNameExecution(unittest.TestCase):
    def test_real_naming_validates_before_any_iterator_or_mutation(self):
        header = (ROOT / 'funnel-arm/src/core/memory.h').read_text()
        source = (ROOT / 'funnel-arm/src/core/memory.cpp').read_text()
        valid = method(header, 'bool IsValidMapping(')
        naming = method(source, 'bool MemoryManager::NameVirtualRange(')
        code = r'''
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <limits>
#include <map>
#include <mutex>
#include <string>
#include <string_view>
using u64=uint64_t;using VAddr=u64;
constexpr u64 operator""_KB(unsigned long long n){return n*1024;}
namespace Common {
u64 AlignUp(u64 v,u64 a){return (v+a-1)&~(a-1);}
u64 AlignDown(u64 v,u64 a){return v&~(a-1);}
}
struct Vma {u64 base,size;std::string name;bool free{};bool IsFree()const{return free;}};
struct MemoryManager {
std::map<u64,Vma> vma_map;std::mutex mutex,unmap_mutex;int lookups{},carves{},merges{};
auto FindVMA(u64 a){++lookups;auto i=vma_map.upper_bound(a);assert(i!=vma_map.begin());return --i;}
auto CarveVMA(u64 a,u64 size){
 ++carves;auto i=FindVMA(a);auto old=i->second;vma_map.erase(i);
 if(a>old.base)vma_map.emplace(old.base,Vma{old.base,a-old.base,old.name,old.free});
 if(a+size<old.base+old.size)vma_map.emplace(a+size,Vma{a+size,old.base+old.size-a-size,old.name,old.free});
 return vma_map.emplace(a,Vma{a,size,old.name,old.free}).first;
}
auto MergeAdjacent(std::map<u64,Vma>&,std::map<u64,Vma>::iterator i){++merges;return i;}
bool NameVirtualRange(VAddr,u64,std::string_view);
''' + valid + r'''
};
''' + naming + r'''
int main(){
MemoryManager m;
auto reject=[&](u64 a,u64 s){
 auto before=m.vma_map;int calls=m.lookups+m.carves+m.merges;
 assert(!m.NameVirtualRange(a,s,"invalid"));assert(calls==m.lookups+m.carves+m.merges);
 assert(before.size()==m.vma_map.size());for(auto &[base,v]:before)assert(m.vma_map.at(base).name==v.name);
};
reject(0,0x4000);reject(0x7f00000000,0x100000);
m.vma_map.emplace(0x10000,Vma{0x10000,0x8000,"original"});
reject(0,0x4000);reject(0xffff,1);reject(0x7f00000000,0x100000);
reject(0x10000,0);reject(UINT64_MAX-10,20);reject(UINT64_MAX-0x4000,0x3fff);
reject(0x17fff,2); // rounded end crosses the final VMA, not just aligned(size).
m.vma_map.emplace(0x20000,Vma{0x20000,0x4000,"second"});
reject(0x10000,0x14000); // gap: no partial renames before rejection.
assert(m.NameVirtualRange(0x10001,2,"part"));
assert(m.vma_map.at(0x10000).size==0x4000&&m.vma_map.at(0x10000).name=="part");
assert(m.vma_map.at(0x14000).name=="original");
assert(m.NameVirtualRange(0x10000,0x8000,"both"));
assert(m.vma_map.at(0x10000).name=="both"&&m.vma_map.at(0x14000).name=="both");
m.vma_map.emplace(0x18000,Vma{0x18000,0x8000,"free",true});
assert(m.NameVirtualRange(0x14000,0x10000,"spanning"));
assert(m.vma_map.at(0x14000).name=="spanning"&&m.vma_map.at(0x20000).name=="spanning");
assert(m.vma_map.at(0x18000).name=="free");
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-vma-name-') as temp:
            folder = Path(temp)
            unit = folder / 'range.cpp'
            unit.write_text(code)
            binary = folder / ('range.exe' if msvc else 'range')
            args = [*compiler, '/UNDEBUG', str(unit), '/Fe:' + str(binary)] if msvc else [
                *compiler, '-UNDEBUG', str(unit), '-o', str(binary)]
            subprocess.run(args, cwd=folder, env=env, check=True, capture_output=True)
            subprocess.run([str(binary)], cwd=folder, check=True)

    def test_kernel_reports_invalid_range_but_pthread_name_is_independent(self):
        kernel = (ROOT / 'funnel-arm/src/core/libraries/kernel/memory.cpp').read_text()
        call = method(kernel, 's32 PS4_SYSV_ABI sceKernelSetVirtualRangeName(')
        self.assertIn('memory->NameVirtualRange', call)
        self.assertIn('? ORBIS_OK : ORBIS_KERNEL_ERROR_EINVAL', call)


if __name__ == '__main__':
    unittest.main()
