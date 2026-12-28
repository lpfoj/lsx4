"""Execute the actual FEX probe with modern and flag-ignoring kernel results."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from tests.test_ps4_shader_mbcnt_execution import compiler_command
from tests.test_ps4_virtual_range_name_execution import method
from tools.fex.prepare_android_host_va_overlay import prepare

SOURCE = Path('D:/LProj/PetProj/lsx4-gold-play-release-20261013/gold-fex-sources/fex-source')


class HostVaExecution(unittest.TestCase):
    def test_exact_production_probe_rejects_relocated_hint_and_stale_errno(self):
        if not SOURCE.is_dir():
            self.skipTest('Pinned production FEX source is required')
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-host-va-') as temp:
            folder = Path(temp)
            patched = prepare(SOURCE, folder / 'overlay')
            original = method((SOURCE / 'FEXCore/Source/Utils/Allocator.cpp').read_text(),
                              'FEX_DEFAULT_VISIBILITY size_t GetHostVABits()')
            corrected = method(patched.read_text(), 'FEX_DEFAULT_VISIBILITY size_t GetHostVABits()')
            preamble = r'''
#include <array>
#include <cassert>
#include <cerrno>
#include <cstdint>
#include <cstdlib>
#include <stdexcept>
#define FEX_DEFAULT_VISIBILITY
#define PROT_NONE 0
#define MAP_FIXED_NOREPLACE 0x100000
#define MAP_PRIVATE 2
#define MAP_ANONYMOUS 0x20
#define LOGMAN_MSG_A_FMT(...) throw std::runtime_error("unknown VA")
#define FEX_UNREACHABLE throw std::runtime_error("unreachable")
namespace FEXCore::Utils {constexpr size_t FEX_PAGE_SIZE=4096;}
int mode{},unmaps{};void* last{};
void* mmap(void* addr,size_t size,int prot,int flags,int fd,int offset){
 assert(size==4096&&prot==0&&flags==(MAP_FIXED_NOREPLACE|MAP_PRIVATE|MAP_ANONYMOUS));
 assert(fd==-1&&offset==0);
 auto a=reinterpret_cast<uintptr_t>(addr);
 if(mode==3){errno=EEXIST;last=reinterpret_cast<void*>(0x40000000);return last;}
 auto bits=mode==4?48:39;
 if(a < (1ULL<<bits)){
   if(mode==2){errno=EEXIST;return reinterpret_cast<void*>(~0ULL);}
   last=addr;return addr;
 }
 if(mode==1){last=reinterpret_cast<void*>(0x40000000);return last;}
 errno=EINVAL;return reinterpret_cast<void*>(~0ULL);
}
int munmap(void* addr,size_t size){assert(addr==last&&size==4096);++unmaps;errno=EEXIST;return 0;}
'''
            main = r'''
int main(int argc,char**argv){
assert(argc==2);mode=std::atoi(argv[1]);
try{
 auto bits=GetHostVABits();
 if(mode==3)return 4;
 if(bits!=(mode==4?48:39))return 5;
 assert(GetHostVABits()==bits);
 if(mode==1)assert(unmaps==6); // all high relocated probes were released.
 return 0;
}catch(const std::runtime_error&){return mode==3?0:6;}
}
'''
            for label, body in [('original', original), ('fixed', corrected)]:
                unit = folder / (label + '.cpp')
                unit.write_text(preamble + body + main)
                binary = folder / (label + ('.exe' if msvc else ''))
                args = [*compiler, '/UNDEBUG', str(unit), '/Fe:' + str(binary)] if msvc else [
                    *compiler, '-UNDEBUG', str(unit), '-o', str(binary)]
                subprocess.run(args, cwd=folder, env=env, check=True, capture_output=True)
                for mode in range(5):
                    result = subprocess.run([str(binary), str(mode)], cwd=folder)
                    expected = 5 if label=='original' and mode==1 else 4 if label=='original' and mode==3 else 0
                    self.assertEqual(expected, result.returncode, (label, mode))


if __name__ == '__main__':
    unittest.main()
