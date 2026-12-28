"""Execute the production stack query with Android's returning assertions."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]

def method(text, signature):
    start = text.index(signature)
    opening = text.index('{', start)
    end, depth = opening + 1, 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]

class StackAddressSafety(unittest.TestCase):
    def test_real_query_rejects_unmapped_addresses_and_preserves_stack_bounds(self):
        header = (ROOT/'funnel-arm/src/core/memory.h').read_text()
        source = (ROOT/'funnel-arm/src/core/memory.cpp').read_text()
        valid = method(header, 'bool IsValidMapping(')
        lookup = method(header, 'VMAHandle FindVMA(')
        query = method(source, 's32 MemoryManager::IsStack(')
        code = r'''
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <limits>
#include <map>
#include <mutex>
#include <shared_mutex>
using s32=int32_t;using u32=uint32_t;using u64=uint64_t;using VAddr=u64;
constexpr s32 ORBIS_OK=0,ORBIS_KERNEL_ERROR_EACCES=-13;
int nonfatal_assertions=0;
// Production Android assert_fail_impl logs and returns. It is not a bounds guard.
#define ASSERT_MSG(condition,...) do {if(!(condition)) ++nonfatal_assertions;} while(0)
namespace Core {
enum class VMAType {Free,Direct,Stack};
enum class MemoryProt {NoAccess,ReadWrite};
struct VirtualMemoryArea {
    u64 base,size;VMAType type;MemoryProt prot;
    bool IsFree()const{return type==VMAType::Free;}
};
struct MemoryManager {
    using VMAMap=std::map<VAddr,VirtualMemoryArea>;
    using VMAHandle=VMAMap::iterator;
    VMAMap vma_map;std::shared_mutex mutex;
    s32 IsStack(VAddr,void**,void**);
''' + valid + lookup + r'''
};
''' + query + r'''
}
int main(){
    Core::MemoryManager memory;
    auto invalid=[&](u64 address){
        void *start=reinterpret_cast<void*>(0x1111),*end=reinterpret_cast<void*>(0x2222);
        assert(memory.IsStack(address,&start,&end)==ORBIS_KERNEL_ERROR_EACCES);
        assert(start==reinterpret_cast<void*>(0x1111)&&end==reinterpret_cast<void*>(0x2222));
    };
    invalid(0);invalid(UINT64_MAX); // Empty map must never decrement end().
    using Core::VMAType;using Core::MemoryProt;using Core::VirtualMemoryArea;
    memory.vma_map.emplace(0x10000,VirtualMemoryArea{0x10000,0x1000,VMAType::Stack,MemoryProt::NoAccess});
    memory.vma_map.emplace(0x11000,VirtualMemoryArea{0x11000,0x2000,VMAType::Stack,MemoryProt::ReadWrite});
    memory.vma_map.emplace(0x13000,VirtualMemoryArea{0x13000,0x1000,VMAType::Stack,MemoryProt::NoAccess});
    memory.vma_map.emplace(0x14000,VirtualMemoryArea{0x14000,0x1000,VMAType::Free,MemoryProt::NoAccess});
    memory.vma_map.emplace(0x15000,VirtualMemoryArea{0x15000,0x1000,VMAType::Direct,MemoryProt::ReadWrite});
    invalid(0);invalid(0xffff);invalid(0x14000);invalid(0x16000);invalid(0x20000);invalid(UINT64_MAX);
    for(u64 address:{0x10000,0x11000,0x12fff,0x13000,0x13fff}){
        void *start=nullptr,*end=nullptr;
        assert(memory.IsStack(address,&start,&end)==ORBIS_OK);
        assert(start==reinterpret_cast<void*>(0x11000)&&end==reinterpret_cast<void*>(0x13000));
        assert(memory.IsStack(address,nullptr,nullptr)==ORBIS_OK);
    }
    void *start=reinterpret_cast<void*>(1),*end=reinterpret_cast<void*>(1);
    assert(memory.IsStack(0x15000,&start,&end)==ORBIS_OK);assert(start==nullptr&&end==nullptr);
    assert(nonfatal_assertions==0);
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-isstack-') as temp:
            folder = Path(temp)
            unit = folder/'stack.cpp'
            unit.write_text(code)
            binary = folder/('stack.exe' if msvc else 'stack')
            args = [*compiler, '/UNDEBUG', str(unit), '/Fe:'+str(binary)] if msvc else [
                *compiler, '-UNDEBUG', str(unit), '-o', str(binary)]
            subprocess.run(args, cwd=folder, env=env, check=True, capture_output=True)
            completed = subprocess.run([str(binary)], cwd=folder, capture_output=True, timeout=15)
            self.assertEqual(completed.returncode, 0,
                             'Production IsStack must reject unmapped addresses before any unchecked VMA iterator')

if __name__ == '__main__':
    unittest.main()
