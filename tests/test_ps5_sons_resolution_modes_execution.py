"""Execute the exact original/patched Unity mode loop and guarded private-image patch."""
from pathlib import Path
import re
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT/'src/executor/ps5_desktop/sons_resolution_modes.h'


class SonsResolutionModes(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_exact_revision_scope_two_bytes_and_real_original_loop(self):
        source = HEADER.read_text()
        signature = source.split('static constexpr char original[] =',1)[1].split(';',1)[0]
        raw = bytes(int(x,16) for x in re.findall(r'\\x([0-9a-f]{2})', signature))
        self.assertEqual(len(raw),174)
        self.execute(r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <vector>
#include <windows.h>
#include "HEADER"
using namespace Lsx4::Ps5Desktop;
constexpr unsigned char original[]={BYTES};
struct Resolution {uint32_t width,height;uint64_t refresh;};
struct ResolutionArray {Resolution* data;uint64_t unused,count,capacity;};
void ExecuteLoop(unsigned char* code, ResolutionArray* array) {
 // Original guest leaf uses SysV RSI; preserve Windows callee-saved RSI.
 unsigned char wrapper[]={0x56,0x48,0x89,0xce,0x48,0xb8,
   0,0,0,0,0,0,0,0,0xff,0xd0,0x5e,0xc3};
 auto function=reinterpret_cast<uint64_t>(code);
 std::memcpy(wrapper+6,&function,8);
 auto executable=static_cast<unsigned char*>(VirtualAlloc(nullptr,4096,MEM_COMMIT|MEM_RESERVE,PAGE_EXECUTE_READWRITE));
 assert(executable);std::memcpy(executable,wrapper,sizeof(wrapper));
 FlushInstructionCache(GetCurrentProcess(),executable,sizeof(wrapper));
 reinterpret_cast<void(*)(ResolutionArray*)>(executable)(array);
 assert(VirtualFree(executable,0,MEM_RELEASE));
}
int main(){
 constexpr size_t off=0x1550a60;
 std::vector<uint8_t> image(off+sizeof(original)+16,0xa5);
 std::copy(std::begin(original),std::end(original),image.begin()+off);
 const auto control=image;
 assert(!AddSonsLowResolutionModes(image,"PPSA28997",false));assert(image==control);
 for(auto title:{"","PPSA289970","PPSA02929","CUSA00785","PPSA03061"}){
   assert(!AddSonsLowResolutionModes(image,title,true));assert(image==control);
 }
 assert(!AddSonsLowResolutionModes({},"PPSA28997",true));
 assert(!AddSonsLowResolutionModes(std::span<uint8_t>{image}.first(off+sizeof(original)-1),"PPSA28997",true));
 assert(image==control);
 // Every instruction byte, including the allocator slow branch, is identity-checked.
 for(size_t i=0;i<sizeof(original);++i){
   image[off+i]^=1;const auto before=image;
   assert(!AddSonsLowResolutionModes(image,"PPSA28997",true));assert(image==before);
   image[off+i]^=1;
 }
 assert(AddSonsLowResolutionModes(image,"PPSA28997",true));
 size_t differences=0;for(size_t i=0;i<image.size();++i)if(image[i]!=control[i]){
   ++differences;assert((i==off+21 && control[i]==0x80 && image[i]==0x40) ||
                       (i==off+22 && control[i]==7 && image[i]==1));
 }
 assert(differences==2);const auto patched=image;
 assert(!AddSonsLowResolutionModes(image,"PPSA28997",true));assert(image==patched);
 auto code=static_cast<unsigned char*>(VirtualAlloc(nullptr,4096,MEM_COMMIT|MEM_RESERVE,PAGE_EXECUTE_READWRITE));
 assert(code);
 std::array<Resolution,32> modes{};ResolutionArray a{modes.data(),1,0,64};
 std::memcpy(code,original,sizeof(original));ExecuteLoop(code,&a);assert(a.count==9);
 const auto baseline=modes;
 std::memcpy(code,image.data()+off,sizeof(original));a.count=0;ExecuteLoop(code,&a);
 assert(a.count==14);
 for(size_t i=0;i<a.count;++i){assert(modes[i].height==modes[i].width*9/16);assert(modes[i].refresh==0x100000000ULL);}
 for(size_t i=0;i<9;++i)assert(std::memcmp(&modes[i+5],&baseline[i],sizeof(Resolution))==0);
 assert(modes[0].width==320 && modes[0].height==180);
 assert(modes[1].width==640 && modes[1].height==360);
 assert(modes[2].width==960 && modes[2].height==540);
 assert(modes[3].width==1280 && modes[3].height==720);
 assert(modes[4].width==1600 && modes[4].height==900);
 assert(VirtualFree(code,0,MEM_RELEASE));
}
'''.replace('HEADER',HEADER.as_posix()).replace('BYTES',','.join(hex(x) for x in raw)))

    def test_loader_before_relocation_protection_and_scoped_module_routes(self):
        loader=(ROOT/'funnel-arm/src/ps5_desktop/nextgen_loader.cpp').read_text()
        body=execution.block(loader,'bool LoadNextGenExecutable(')
        hook=body.index('options.prepare_private_image({')
        self.assertGreater(hook,body.index('!ReadSegmentBytes('))
        self.assertLess(hook,body.index('!ApplyRelaTable('))
        self.assertLess(hook,body.index('!ProtectAndRegister('))
        runtime=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        eboot=execution.block(runtime,'extern "C" int executor_lsx4_ps5_runtime_load_eboot(')
        module=execution.block(runtime,'extern "C" int executor_lsx4_ps5_runtime_load_module(')
        self.assertIn('resolution_title == "PPSA28997"',eboot)
        self.assertIn('!Ps5MarkerAppliesToTitle(low_resolution_marker, {})',eboot)
        self.assertIn('Ps5MarkerAppliesToTitle(low_resolution_marker, resolution_title)',eboot)
        self.assertLess(eboot.index('loader_options.prepare_private_image ='),eboot.index('LoadNextGenExecutable('))
        self.assertNotIn('AddSonsLowResolutionModes',module)
        self.assertIn('IsSonsPipelineAssetModule(',module)
        self.assertIn('unsigned(half) + unsigned(third) + unsigned(sixth) == 1u',module)


if __name__=='__main__':unittest.main()
