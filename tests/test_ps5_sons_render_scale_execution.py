"""Execute original/patched inlined URP scale; preserve load and module/title scope."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
ROOT=Path(__file__).resolve().parents[1]

class SonsRenderScale(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_real_camera_scale_values_scope_revision_and_first_read(self):
        header=(ROOT/'src/executor/ps5_desktop/sons_render_scale.h').as_posix()
        self.execute(r'''
#include <algorithm>
#include <cassert>
#include <vector>
#include <windows.h>
#include "HEADER"
using namespace Lsx4::Ps5Desktop;
float CallCameraScale(const uint8_t* body,void* asset,bool relocate_original){
 unsigned char prefix[]={0x41,0x55,0x53,0x49,0x89,0xcd,0x48,0x89,0xd3,
   0xb8,0,0,0x80,0x3f,0xc5,0xf9,0x6e,0xc8}; // r13=asset,rbx=camera,xmm1=1.
 auto executable=static_cast<unsigned char*>(VirtualAlloc(nullptr,4096,MEM_COMMIT|MEM_RESERVE,PAGE_EXECUTE_READWRITE));
 assert(executable);std::memcpy(executable,prefix,sizeof(prefix));
 auto code=executable+sizeof(prefix);std::memcpy(code,body,55);
 unsigned char suffix[]={0x5b,0x41,0x5d,0xc3};std::memcpy(code+55,suffix,sizeof(suffix));
 if(relocate_original){
   constexpr uint32_t constants[]={0x7fffffff,0x3d4ccccd,0x3f800000};
   constexpr int at[]={11,27,37},end[]={15,32,41};
   for(int i=0;i<3;++i){
     std::memcpy(code+256+i*4,&constants[i],4);
     int32_t disp=256+i*4-end[i];std::memcpy(code+at[i],&disp,4);
   }
 }
 std::array<uint8_t,512> camera{};
 FlushInstructionCache(GetCurrentProcess(),executable,4096);
 reinterpret_cast<void(*)(void*,void*)>(executable)(asset,camera.data());
 float result{};std::memcpy(&result,camera.data()+0x14c,4);
 assert(VirtualFree(executable,0,MEM_RELEASE));return result;
}
int main(){
 constexpr size_t off=0x4162822;
 constexpr std::array<uint8_t,55> original{
   0xc4,0xc1,0x7a,0x10,0x45,0x60,0xc4,0xe2,0x79,0x18,0x15,0xa7,0xd2,0x31,0x01,
   0xc5,0xf2,0x5c,0xc8,0xc5,0xf0,0x54,0xca,0xc5,0xf2,0xc2,0x0d,0xd6,0xcf,0x31,0x01,0x01,
   0xc4,0xe2,0x79,0x18,0x15,0x95,0xcc,0x31,0x01,0xc4,0xe3,0x79,0x4a,0xca,0x10,
   0xc5,0xfa,0x11,0x8b,0x4c,0x01,0x00,0x00};
 std::vector<uint8_t> image(off+64,0xa5);
 std::copy(original.begin(),original.end(),image.begin()+off);const auto control=image;
 assert(IsSonsPipelineAssetModule("PPSA28997","Il2cppUserAssemblies.prx"));
 assert(!IsSonsPipelineAssetModule("PPSA289970","Il2cppUserAssemblies.prx"));
 for(auto title:{"","PPSA02929","PPSA03061","CUSA00785"}){
   assert(!SetSonsPipelineRenderScale(image,title,"Il2cppUserAssemblies.prx",2));assert(image==control);
 }
 for(auto module:{"eboot.bin","Il2cppUserAssemblies.prx.other","SomeOther.prx"}){
   assert(!SetSonsPipelineRenderScale(image,"PPSA28997",module,2));assert(image==control);
 }
 for(auto divisor:{0u,1u,4u,12u,UINT32_MAX}){
   assert(!SetSonsPipelineRenderScale(image,"PPSA28997","Il2cppUserAssemblies.prx",divisor));assert(image==control);
 }
 assert(!SetSonsPipelineRenderScale({},"PPSA28997","Il2cppUserAssemblies.prx",2));
 assert(!SetSonsPipelineRenderScale(std::span<uint8_t>{image}.first(off+54),"PPSA28997","Il2cppUserAssemblies.prx",2));
 for(size_t i=0;i<55;++i){
   image[off+i]^=1;const auto before=image;
   assert(!SetSonsPipelineRenderScale(image,"PPSA28997","Il2cppUserAssemblies.prx",2));assert(image==before);
   image[off+i]^=1;
 }
 std::array<uint8_t,128> asset{};float configured=0.85f;
 std::memcpy(asset.data()+0x60,&configured,4);
 assert(CallCameraScale(original.data(),asset.data(),true)==configured);
 for(auto divisor:{2u,3u,6u}){
   image=control;assert(SetSonsPipelineRenderScale(image,"PPSA28997","Il2cppUserAssemblies.prx",divisor));
   // Original memory access instruction is byte-exact and still executes first.
   assert(std::memcmp(image.data()+off,original.data(),6)==0);
   assert(std::equal(image.begin(),image.begin()+off,control.begin()));
   assert(std::equal(image.begin()+off+47,image.end(),control.begin()+off+47));
   assert(CallCameraScale(image.data()+off,asset.data(),false)==1.0f/static_cast<float>(divisor));
   configured=0.25f;std::memcpy(asset.data()+0x60,&configured,4);
   assert(CallCameraScale(image.data()+off,asset.data(),false)==1.0f/static_cast<float>(divisor));
   const auto patched=image;
   assert(!SetSonsPipelineRenderScale(image,"PPSA28997","Il2cppUserAssemblies.prx",divisor));assert(image==patched);
 }
}
'''.replace('HEADER',header))

if __name__=='__main__':unittest.main()
