"""Execute the whole original/patched native buffer-reconfiguration routine.

Only external helpers/imports are doubled, at their original relative targets in
one owned host image. No instruction in the 2533-byte routine is redirected or
shortened. Native RT-description, allocation, attribute and registration calls
must all carry the requested dimensions; metadata-only success is a negative
control, not evidence that scanout resized.
"""
from pathlib import Path
import hashlib
import re
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / 'src/executor/ps5_desktop/sons_native_fullscreen.h'
ORIGINAL_SHA = 'c186f0cbee221f44cdcefedebfeda0a1d7f2035e31caaca2c447f289c2f81ede'


class SonsNativeFullscreen(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_full_original_function_identity_and_only_three_guard_bytes(self):
        text = HEADER.read_text()
        encoded = text.split('inline constexpr char Original[] =', 1)[1].split(';', 1)[0]
        raw = bytes(int(x, 16) for x in re.findall(r'\\x([0-9a-f]{2})', encoded))
        self.assertEqual(len(raw), 2533)
        self.assertEqual(hashlib.sha256(raw).hexdigest(), ORIGINAL_SHA)
        self.assertIn(ORIGINAL_SHA, text)
        self.execute(r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <vector>
#include "HEADER"
using namespace Lsx4::Ps5Desktop;
int main() {
 using namespace SonsNativeFullscreenDetail;
 constexpr auto n=sizeof(Original)-1;
 std::vector<uint8_t> image(Offset+n+32,0xa5);
 std::memcpy(image.data()+Offset,Original,n);const auto control=image;
 auto patch=[&](auto title,auto file,bool on){
   return LowerSonsNativeFullscreenMinimum(image,title,file,on);
 };
 assert(!patch("PPSA28997","eboot.bin",false));assert(image==control);
 for(auto title:{"","PPSA289970","PPSA02929","PPSA03061","CUSA00785"}) {
   assert(!patch(title,"eboot.bin",true));assert(image==control);
 }
 for(auto file:{"","Il2cppUserAssemblies.prx","other.prx","eboot.bin.other","dir/eboot.bin"}) {
   assert(!patch("PPSA28997",file,true));assert(image==control);
 }
 assert(!LowerSonsNativeFullscreenMinimum({},"PPSA28997","eboot.bin",true));
 assert(!LowerSonsNativeFullscreenMinimum(std::span<uint8_t>{image}.first(Offset+n-1),
   "PPSA28997","eboot.bin",true));assert(image==control);
 // Every byte of BOTH admission and the actual allocation/registration/error
 // continuation is checked before the first edit, not only a short prefix.
 for(size_t i=0;i<n;++i) {
   image[Offset+i]^=1;
   std::array<uint8_t,n> before{};std::memcpy(before.data(),image.data()+Offset,n);
   assert(!patch("PPSA28997","eboot.bin",true));
   assert(std::memcmp(before.data(),image.data()+Offset,n)==0);
   image[Offset+i]^=1;
 }
 assert(image==control);assert(patch("PPSA28997","eboot.bin",true));
 size_t changes=0;
 for(size_t i=0;i<image.size();++i) if(image[i]!=control[i]) {
   ++changes;assert(i==Offset+0xa9||i==Offset+0xf0||i==Offset+0xfe);
   assert(control[i]==7&&image[i]==2);
 }
 assert(changes==3);const auto patched=image;
 assert(!patch("PPSA28997","eboot.bin",true));assert(image==patched);
}
'''.replace('HEADER', HEADER.as_posix()))

    def test_composed_private_image_checks_both_spans_before_any_write(self):
        modes = (ROOT / 'src/executor/ps5_desktop/sons_resolution_modes.h').read_text()
        encoded = modes.split('static constexpr char original[] =', 1)[1].split(';', 1)[0]
        raw = bytes(int(x, 16) for x in re.findall(r'\\x([0-9a-f]{2})', encoded))
        self.assertEqual(len(raw), 174)
        self.execute(r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <vector>
#include "HEADER"
using namespace Lsx4::Ps5Desktop;
constexpr uint8_t modes[]={MODE_BYTES};
int main(){
 using namespace SonsNativeFullscreenDetail;
 constexpr auto n=sizeof(Original)-1,m=sizeof(modes);
 std::vector<uint8_t> image(SonsResolutionModesOffset+m+32,0xa5);
 std::memcpy(image.data()+Offset,Original,n);
 std::memcpy(image.data()+SonsResolutionModesOffset,modes,m);
 const auto control=image;
 auto compose=[&](auto title,auto file,bool on){
   return ConfigureSonsNativeLowResolution(image,title,file,on);
 };
 assert(HasSonsOriginalNativeFullscreen(image)&&HasSonsOriginalResolutionModes(image));
 assert(image==control); // BOTH validators are read-only.
 assert(!compose("PPSA28997","eboot.bin",false));assert(image==control);
 for(auto title:{"","PPSA289970","PPSA02929","PPSA03061","CUSA00785"}){
   assert(!compose(title,"eboot.bin",true));assert(image==control);
 }
 for(auto file:{"","Il2cppUserAssemblies.prx","other.prx","eboot.bin.other","dir/eboot.bin"}){
   assert(!compose("PPSA28997",file,true));assert(image==control);
 }
 assert(!ConfigureSonsNativeLowResolution({},"PPSA28997","eboot.bin",true));
 for(auto length:{Offset-1,Offset+n-1,SonsResolutionModesOffset+m-1}){
   assert(!ConfigureSonsNativeLowResolution(std::span<uint8_t>{image}.first(length),
     "PPSA28997","eboot.bin",true));assert(image==control);
 }
 // A bad byte in EITHER full original leaves BOTH spans byte-for-byte intact.
 for(unsigned span=0;span<2;++span){
   const auto at=span?SonsResolutionModesOffset:Offset, count=span?m:n;
   for(size_t i=0;i<count;++i){
     image[at+i]^=1;
     std::array<uint8_t,n> native_before{};std::array<uint8_t,m> modes_before{};
     std::memcpy(native_before.data(),image.data()+Offset,n);
     std::memcpy(modes_before.data(),image.data()+SonsResolutionModesOffset,m);
     assert(!compose("PPSA28997","eboot.bin",true));
     assert(std::memcmp(native_before.data(),image.data()+Offset,n)==0);
     assert(std::memcmp(modes_before.data(),image.data()+SonsResolutionModesOffset,m)==0);
     assert(image[Offset-1]==0xa5&&image[Offset+n]==0xa5);
     assert(image[SonsResolutionModesOffset-1]==0xa5&&image[SonsResolutionModesOffset+m]==0xa5);
     image[at+i]^=1;
   }
 }
 assert(image==control);
 // Mixed/already-patched images are not an invitation to complete half a config.
 assert(AddSonsLowResolutionModes(image,"PPSA28997",true));const auto modes_only=image;
 assert(!compose("PPSA28997","eboot.bin",true));assert(image==modes_only);
 image=control;assert(LowerSonsNativeFullscreenMinimum(image,"PPSA28997","eboot.bin",true));
 const auto native_only=image;
 assert(!compose("PPSA28997","eboot.bin",true));assert(image==native_only);
 image=control;assert(compose("PPSA28997","eboot.bin",true));
 size_t changes=0;
 for(size_t i=0;i<image.size();++i)if(image[i]!=control[i]){
   ++changes;assert(i==Offset+0xa9||i==Offset+0xf0||i==Offset+0xfe||
      i==SonsResolutionModesOffset+21||i==SonsResolutionModesOffset+22);
 }
 assert(changes==5);
 auto separate=control;
 assert(AddSonsLowResolutionModes(separate,"PPSA28997",true));
 assert(LowerSonsNativeFullscreenMinimum(separate,"PPSA28997","eboot.bin",true));
 assert(image==separate); // Same native bytes as the full-routine execution test.
 assert(!HasSonsOriginalNativeFullscreen(image)&&!HasSonsOriginalResolutionModes(image));
 const auto patched=image;assert(!compose("PPSA28997","eboot.bin",true));assert(image==patched);
}
'''.replace('HEADER', HEADER.as_posix()).replace('MODE_BYTES', ','.join(hex(x) for x in raw)))

    def native_fixture(self):
        return r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <initializer_list>
#include <vector>
#include <windows.h>
#include "HEADER"
using namespace Lsx4::Ps5Desktop;
using u8=uint8_t;using u32=uint32_t;using u64=uint64_t;
struct Observation {
 u32 hardware=1,support=0,format=0;int32_t configure_result=0;
 u32 allocations{},attributes{},registrations{},configurations{},logs{},notifications{};
 u32 descriptors{},color_allocations{},descriptor_width{},descriptor_height{};
 u32 attribute_width{},attribute_height{},registered_width{},registered_height{},registered_pitch{};
 u32 registered_count{},registered_handle{},registered_set{},registered_start{},minimum_argument{};
 u64 message{},expected_attribute{},expected_description{},registered_format{},configured_mode{};
 std::array<u64,3> registered_buffers{};
 std::array<u64,3> allocated_color_buffers{};
};
struct Code {
 std::vector<u8> b;
 void op(std::initializer_list<u8> x){b.insert(b.end(),x);}
 void d(u32 x){for(int i=0;i<4;++i)b.push_back(u8(x>>(i*8)));}
 void q(u64 x){for(int i=0;i<8;++i)b.push_back(u8(x>>(i*8)));}
 void r10(u64 x){op({0x49,0xba});q(x);}
 void rax(u64 x){op({0x48,0xb8});q(x);}
 void inc(size_t off){op({0x41,0xff,0x82});d(u32(off));}
 void store32(unsigned reg,size_t off){op({u8(reg>=8?0x45:0x41),0x89,u8(0x82+((reg&7)<<3))});d(u32(off));}
 void store64(unsigned reg,size_t off){op({u8(reg>=8?0x4d:0x49),0x89,u8(0x82+((reg&7)<<3))});d(u32(off));}
 void load32(unsigned reg,size_t off){op({u8(reg>=8?0x45:0x41),0x8b,u8(0x82+((reg&7)<<3))});d(u32(off));}
 void load64(unsigned reg,size_t off){op({u8(reg>=8?0x4d:0x49),0x8b,u8(0x82+((reg&7)<<3))});d(u32(off));}
 size_t jcc(u8 condition){op({0x0f,condition});auto at=b.size();d(0);return at;}
 void target(size_t at){int32_t rel=int32_t(b.size())-int32_t(at+4);std::memcpy(b.data()+at,&rel,4);}
 void check_stack(unsigned reg,size_t expected){
   load64(11,expected); // Every stack observer is confined to THIS native frame.
   op({u8(reg>=8?0x4d:0x4c),0x39,u8(0xd8+(reg&7)),0x74,0x01,0xcc});
 }
};
#define O(member) offsetof(Observation,member)
struct Config {u32 resolution=1,flags=0,hardware=1,support=0;bool strict=false;int32_t configure_result=0;};
struct Result {bool success;Observation o;u32 width,height;};
class NativeImage {
 static constexpr size_t Size=0x2200000, Context=0x2118000,Display=0x2119000,
   Obs=0x211a000,Nodes=0x211b000,Cookie=0x211c000,Description=0x211d000,
   Wrapper=0x211e000,Payload=0x2120000;
 u8* p{};size_t cursor{};
 template<class T> void put(size_t off,T value){assert(off<=Size&&sizeof(T)<=Size-off);std::memcpy(p+off,&value,sizeof(value));}
 template<class T> T get(size_t off)const{T v;assert(off<=Size&&sizeof(T)<=Size-off);std::memcpy(&v,p+off,sizeof(v));return v;}
 void bytes(size_t off,const std::vector<u8>& code){assert(off<=Size&&code.size()<=Size-off);std::memcpy(p+off,code.data(),code.size());}
 void install(size_t entry,Code code){
   assert(cursor>=0x2100000&&cursor+code.b.size()<Context);
   Code jump;jump.rax(u64(p+cursor));jump.op({0xff,0xe0});bytes(entry,jump.b);bytes(cursor,code.b);
   cursor=(cursor+code.b.size()+15)&~size_t(15);
 }
 Code observed(){Code c;c.r10(u64(p+Obs));return c;}
 void return_value(size_t entry,u32 value){Code c;c.op({0xb8});c.d(value);c.op({0x31,0xd2,0xc3});install(entry,c);}
 void return_field(size_t entry,size_t field){auto c=observed();c.load32(0,field);c.op({0xc3});install(entry,c);}
 void make_stubs(){
   cursor=0x2100000;
   // Only external helper/import entrypoints are replaced. The whole original
   // function and all internal edges remain byte-exact (apart from 3 edits).
   // Start EVERY external target as a fail-fast trap: an unexpected error/lazy
   // initialization edge must not execute uninitialized host-image bytes.
   Code trap;trap.op({0xcc,0x0f,0x0b});
   for(size_t entry:{0x3a52c0u,0x1a291a0u,0x1642700u,0xc890d0u,0x1a282c0u,
       0x14cd900u,0x154ea60u,0x1a291b0u,0x154f240u,0x3a99a0u,0x3a98c0u,
       0x1550620u,0x3a99f0u,0x3a9a00u,0x3a9a10u,0x3a9420u,0x3ac9c0u,
       0x3ac720u,0x3ac120u,0x1a291d0u,0x1a29270u,0xbf6e50u,0x16430d0u,
       0x81d310u,0x1a28bf0u,0x14cdac0u,0x154eb80u,0x8f2c20u,0x154ec70u,
       0x1a298f0u,0x1a27e10u,0x14cd200u,0x1a27e20u})install(entry,trap);
   for(size_t entry:{0x154ea60u,0x154f240u,0x1a291b0u,0x3a99a0u,0x3a98c0u,
       0x3a99f0u,0x3a9a00u,0x3a9a10u,0x3ac9c0u,0x3ac120u,0x14cdac0u,0x154ec70u})
     return_value(entry,0);
   return_field(0x3a52c0,O(hardware));return_field(0x1a291a0,O(support));
   return_field(0x14cd900,O(format));
   auto c=observed();c.inc(O(logs));c.store64(7,O(message));c.store32(6,O(minimum_argument));
   c.op({0x31,0xc0,0xc3});install(0x1642700,c);
   c=observed();c.inc(O(notifications));c.op({0x31,0xc0,0xc3});install(0x8f2c20,c);
   c=observed();c.inc(O(configurations));c.store64(2,O(configured_mode));
   c.load32(0,O(configure_result));c.op({0xc3});install(0x154eb80,c);
   // Buffer-info constructor writes only its bounded native output frame.
   c=observed();c.check_stack(7,O(expected_description));c.op({0x31,0xc0});
   for(unsigned off=0;off<136;off+=8){c.op({0x48,0x89,0x87});c.d(off);}
   c.op({0xc3});install(0x3a9420,c);
   // Capture the RT descriptor built by ACTUAL instructions 1550121/1550128.
   c=observed();c.check_stack(7,O(expected_description));c.inc(O(descriptors));
   c.op({0x8b,0x47,0x20});c.store32(0,O(descriptor_width));
   c.op({0x8b,0x47,0x24});c.store32(0,O(descriptor_height));
   c.rax(u64(p+Description));c.op({0x8b,0x4f,0x20,0x89,0x08,0x8b,0x4f,0x24,0x89,0x48,0x04,
     0x31,0xd2,0xc3});install(0x3ac720,c);
   // Six bounded resource doubles: 3 auxiliary + 3 actual native color calls.
   c=observed();c.load32(1,O(allocations));c.op({0x83,0xf9,0x10,0x72,0x01,0xcc});
   c.inc(O(allocations));c.op({0x85,0xd2});auto auxiliary=c.jcc(0x84);
   c.check_stack(6,O(expected_attribute));c.inc(O(color_allocations));
   c.op({0x48,0x8b,0x06});c.rax(u64(p+Description));
   c.op({0x48,0x39,0x06,0x74,0x01,0xcc});
   c.target(auxiliary);
   c.rax(u64(p+Nodes));c.op({0x48,0xc1,0xe1,0x05,0x48,0x01,0xc8,0xc3});install(0x1550620,c);
   // Model the imported HLE's complete 0x50B attribute write, with an exact
   // native-frame pointer check before the first write. Register reads it NOW.
   c=observed();c.check_stack(7,O(expected_attribute));c.inc(O(attributes));
   c.store32(1,O(attribute_width));c.store32(8,O(attribute_height));
   c.op({0x49,0x89,0xfb,0x31,0xc0});
   for(unsigned off=0;off<0x50;off+=8)c.op({0x49,0x89,0x43,u8(off)});
   c.op({0x41,0x89,0x53,0x04,0x41,0x89,0x4b,0x0c,0x45,0x89,0x43,0x10,
     0x4d,0x89,0x4b,0x18,0x49,0x89,0x73,0x20,0xc3});install(0x1a291d0,c);
   c=observed();c.check_stack(9,O(expected_attribute));c.check_stack(1,O(expected_description));
   c.op({0x41,0x83,0xf8,0x03,0x74,0x01,0xcc});c.inc(O(registrations));
   c.store32(8,O(registered_count));c.store32(7,O(registered_handle));
   c.store32(6,O(registered_set));c.store32(2,O(registered_start));
   c.op({0x41,0x8b,0x41,0x0c});c.store32(0,O(registered_width));
   c.op({0x41,0x8b,0x41,0x10});c.store32(0,O(registered_height));
   c.op({0x41,0x8b,0x41,0x14});c.store32(0,O(registered_pitch));
   c.op({0x49,0x8b,0x41,0x20});c.store64(0,O(registered_format));
   for(unsigned i=0;i<3;++i){c.op({0x48,0x8b,0x41,u8(i*0x20)});c.store64(0,O(registered_buffers)+i*8);}
   c.op({0x31,0xc0,0xc3});install(0x1a29270,c);
   // Stack-cookie failure and unexpected fatal native calls fail the fixture;
   // no double may silently return success for an unknown edge.
   c={};c.op({0xcc,0x0f,0x0b});install(0x1a298f0,c);install(0x1a28bf0,c);
 }
public:
 NativeImage(){p=static_cast<u8*>(VirtualAlloc(nullptr,Size,MEM_COMMIT|MEM_RESERVE,PAGE_EXECUTE_READWRITE));assert(p);}
 ~NativeImage(){assert(VirtualFree(p,0,MEM_RELEASE));}
 Result run(bool patched,u32 width,u32 height,u32 mode,Config config={}){
   using namespace SonsNativeFullscreenDetail;
   std::memcpy(p+Offset,Original,sizeof(Original)-1);
   if(patched)assert(LowerSonsNativeFullscreenMinimum({p,Size},"PPSA28997","eboot.bin",true));
   std::memset(p+Context,0,0x6000);
   Observation o;o.hardware=config.hardware;o.support=config.support;o.configure_result=config.configure_result;
   put(Obs,o);put(Context+0x10,u64(p+Display));put(Context+0x20,u32(1));
   put(Context+0x38,config.resolution);put(Context+0x3c,u32(1));put(Context+0x70,int32_t(-1));
   put(Display+0xb8,u32(3));put(Display+0xc0,u32(1920));put(Display+0xc4,u32(1080));
   put(0x1e17bc8,u64(p+Cookie));put(Cookie,u64(0xc0dec0defeed1234));
   put(0x20a97b0,u8(1));put(0x20a97a8,u64(config.flags));put(0x20d55a5,u8(config.strict));
   put(0x2088648,u64(0));put(0x203a030,u64(0));
   for(unsigned i=0;i<16;++i)put(Nodes+i*0x20+0x10,u64(p+Payload+i*0x1000));
   make_stubs();
   Code w;w.op({0x56,0x57,0x48,0x83,0xec,0x08});w.r10(u64(p+Obs));
   w.op({0x48,0x8d,0x84,0x24});w.d(u32(-0x98));w.store64(0,O(expected_attribute));
   w.op({0x48,0x8d,0x84,0x24});w.d(u32(-0x180));w.store64(0,O(expected_description));
   w.op({0x48,0xbf});w.q(u64(p+Context));w.op({0xbe});w.d(width);
   w.op({0xba});w.d(height);w.op({0xb9});w.d(mode);w.op({0x45,0x31,0xc0});
   w.rax(u64(p+Offset));w.op({0xff,0xd0,0x48,0x83,0xc4,0x08,0x5f,0x5e,0xc3});bytes(Wrapper,w.b);
   FlushInstructionCache(GetCurrentProcess(),p,Size);
   const bool success=reinterpret_cast<unsigned char(*)()>(p+Wrapper)()!=0;
   o=get<Observation>(Obs);
   for(unsigned i=0;i<3;++i)o.allocated_color_buffers[i]=get<u64>(Nodes+(i+3)*0x20+0x10);
   return {success,o,get<u32>(Display+0xc0),get<u32>(Display+0xc4)};
 }
 bool minimum_message(const Result& r)const{return r.o.message==u64(p+0x1c339c7);}
};
void native(const Result& r,u32 width,u32 height){
 assert(r.success&&r.width==width&&r.height==height);
 assert(r.o.descriptors==1&&r.o.descriptor_width==width&&r.o.descriptor_height==height);
 assert(r.o.allocations==6&&r.o.color_allocations==3);
 assert(r.o.attributes==1&&r.o.attribute_width==width&&r.o.attribute_height==height);
 assert(r.o.registrations==1&&r.o.registered_width==width&&r.o.registered_height==height);
 assert(r.o.registered_pitch==0&&r.o.registered_format==0x8000000000000000ull);
 assert(r.o.registered_count==3&&r.o.registered_handle==1&&r.o.registered_set==0&&r.o.registered_start==0);
 assert(r.o.registered_buffers==r.o.allocated_color_buffers);
 assert(r.o.configurations==1&&r.o.configured_mode==1);
}
void same(const Result& a,const Result& b){
 assert(a.success==b.success&&a.width==b.width&&a.height==b.height);
 assert(a.o.allocations==b.o.allocations&&a.o.descriptors==b.o.descriptors);
 assert(a.o.attributes==b.o.attributes&&a.o.registrations==b.o.registrations);
 assert(a.o.registered_width==b.o.registered_width&&a.o.registered_height==b.o.registered_height);
 assert(a.o.configurations==b.o.configurations&&a.o.configured_mode==b.o.configured_mode);
 assert(a.o.logs==b.o.logs&&a.o.minimum_argument==b.o.minimum_argument);
}
'''.replace('HEADER', HEADER.as_posix())

    def test_actual_native_allocation_attribute_registration_and_old_guards(self):
        self.execute(self.native_fixture() + r'''
int main(){
 NativeImage im;
 // BOTH native resolution-class branches and every real fullscreen mode.
 for(u32 resolution:{1u,2u})for(u32 mode:{0u,1u,2u})
 for(u32 width:{640u,960u,1280u,1600u}) {
   Config c;c.resolution=resolution;
   auto old=im.run(false,width,width*9/16,mode,c);
   assert(!old.success&&old.o.attributes==0&&old.o.registrations==0&&old.o.allocations==0);
   assert(im.minimum_message(old)&&old.o.minimum_argument==1920);
   native(im.run(true,width,width*9/16,mode,c),width,width*9/16);
 }
 // The NEW minimum and signed rejection remain real failures, no native calls.
 for(u32 resolution:{0u,1u,2u,3u,99u})for(u32 width:{0u,1u,320u,639u,0xffffffffu}) {
   Config c;c.resolution=resolution;auto r=im.run(true,width,360,0,c);
   assert(!r.success&&r.o.allocations==0&&r.o.attributes==0&&r.o.registrations==0);
   assert(im.minimum_message(r)&&r.o.minimum_argument==640);
 }
 // Full existing legal list, format/refresh policy and old upper bound survive.
 for(u32 resolution:{1u,2u})for(u32 width:{1920u,2240u,2560u,2880u,3200u,3360u,3520u,3680u,3840u}) {
   Config c;c.resolution=resolution;
   auto old=im.run(false,width,width*9/16,0,c), now=im.run(true,width,width*9/16,0,c);
   native(old,width,width*9/16);native(now,width,width*9/16);same(old,now);
 }
 // Width multiple and 16:9 failures still reject before allocation/registration.
 for(auto shape:{std::pair{641u,360u},std::pair{960u,539u},std::pair{1280u,721u},std::pair{1601u,900u}}) {
   auto r=im.run(true,shape.first,shape.second,0);
   assert(!r.success&&r.o.logs&&r.o.allocations==0&&r.o.attributes==0&&r.o.registrations==0);
 }
 // Support/hardware query and strict/non-strict ceiling behavior are unchanged.
 for(u32 resolution:{1u,2u})for(u32 hardware:{0u,1u})for(u32 support:{0u,1u})
 for(u32 flags:{0u,2u})for(bool strict:{false,true})for(u32 width:{4160u,5120u,7680u,8000u}) {
   Config c;c.resolution=resolution;c.hardware=hardware;c.support=support;c.flags=flags;c.strict=strict;
   same(im.run(false,width,width*9/16,0,c),im.run(true,width,width*9/16,0,c));
 }
 // Existing unknown/metadata-only mode semantics are NOT rerouted by this patch.
 for(u32 mode:{3u,4u,7u,0x7fffffffu})for(u32 width:{640u,960u,1920u}) {
   auto old=im.run(false,width,width*9/16,mode), now=im.run(true,width,width*9/16,mode);
   same(old,now);assert(now.success&&now.width==width&&now.height==width*9/16);
   assert(!now.o.allocations&&!now.o.attributes&&!now.o.registrations&&!now.o.configurations);
 }
 // An actual post-registration configuration failure still returns failure.
 Config failure;failure.configure_result=int32_t(0x80290001u);
 auto low=im.run(true,960,540,0,failure);assert(!low.success&&low.o.registrations==1);
 same(im.run(false,1920,1080,0,failure),im.run(true,1920,1080,0,failure));
}
'''.replace('HEADER', HEADER.as_posix()))


if __name__ == '__main__':
    unittest.main()
