"""Execute the actual Sons resolution-index consumer and its native call policy."""
from pathlib import Path
import hashlib
import re
import unittest
from tests import test_exact_snapshot_retry_execution as execution
from tests import test_ps5_sons_native_fullscreen_execution as native_execution

ROOT = Path(__file__).resolve().parents[1]
HEADER = ROOT / 'src/executor/ps5_desktop/sons_native_fullscreen.h'
ORIGINAL_SHA = 'd26e289e874571ed3e54d0d005846d00c78795ebdac39bb764c6a14c7aed550f'


class SonsFullscreenCaller(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_actual_loader_function_pointer_callbacks_compose_without_overwrite(self):
        runtime = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        caller = execution.block(runtime, 'void PrepareSonsNativeFullscreenCallerImage(')
        scale = execution.block(runtime, 'void PrepareSonsPipelineScaleImage(')
        module = runtime.split('extern "C" int executor_lsx4_ps5_runtime_load_module(', 1)[1]
        selection = module.split('#ifdef __ANDROID__', 1)[1].split(
            '\n#endif\n    if (!Funnel::Ps5Desktop::LoadNextGenExecutable(', 1)[0]
        loader = (ROOT / 'funnel-arm/src/ps5_desktop/nextgen_loader.h').read_text()
        member = re.search(r'void \(\*prepare_private_image\)\(std::span<std::uint8_t>\)\{\};', loader)
        self.assertIsNotNone(member)
        render_header = ROOT / 'src/executor/ps5_desktop/sons_render_scale.h'
        original = re.search(r'constexpr std::array<std::uint8_t,55> original\{.*?\};',
                             render_header.read_text(), re.S).group()
        self.execute(r'''
#define __ANDROID__ 1
#define LSX4_PS5_DESKTOP_PATH 1
#include <algorithm>
#include <atomic>
#include <cassert>
#include <filesystem>
#include <map>
#include <string>
#include <vector>
#include "HEADER"
#include "RENDER_HEADER"
#include "PRESET_HEADER"
using namespace Lsx4::Ps5Desktop;
std::string g_ps5_marker_title;
std::atomic<bool> g_ps5_marker_title_ready{};
struct LoaderOptions { MEMBER };
std::map<std::string,std::string> markers;
std::vector<std::string> logs;
constexpr const char* root="/data/user/0/app.lsx4.android/files/lsx4-home/";
bool Ps5MarkerAppliesToTitle(const char* path,std::string_view title){
 auto it=markers.find(path);if(it==markers.end())return false;
 return it->second.empty()||it->second=="*"||it->second==title;
}
void Ps5DiagnosticFileLine(std::string line){logs.push_back(std::move(line));}
CALLER
SCALE
LoaderOptions select(std::string render_scale_title,const std::string& path){
 LoaderOptions loader_options{};
SELECTION
 return loader_options;
}
void marker(const char* name,const std::string& contents){markers[std::string{root}+name]=contents;}
int main(){
 ORIGINAL
 constexpr size_t scale_offset=0x4162822;
 constexpr size_t caller_offset=SonsNativeFullscreenCallerDetail::Offset;
 constexpr size_t caller_bytes=sizeof(SonsNativeFullscreenCallerDetail::Original)-1;
 static_assert(caller_offset+caller_bytes<scale_offset);
 std::vector<uint8_t> image(scale_offset+original.size()+32,0xa5);
 auto seed=[&]{
   std::memcpy(image.data()+caller_offset,SonsNativeFullscreenCallerDetail::Original,caller_bytes);
   std::copy(original.begin(),original.end(),image.begin()+scale_offset);logs.clear();
 };
 auto run=[&](std::string title,std::string filename,unsigned divisor,bool native,bool has_callback){
   g_ps5_marker_title=title;g_ps5_marker_title_ready=true;
   seed();const auto selected=select(title,filename);
   // This is the actual raw LoaderOptions member, not std::function or a
   // hand-written stand-in lambda. Every extracted callback must convert.
   void (*callback)(std::span<uint8_t>)=selected.prepare_private_image;
   assert(bool(callback)==has_callback);if(callback)callback(image);
   assert(image[caller_offset+0x151]==(native?0xc2:0xc1));
   for(size_t i=0;i<caller_bytes;++i)if(i!=0x151)
     assert(image[caller_offset+i]==uint8_t(SonsNativeFullscreenCallerDetail::Original[i]));
   if(divisor){
     uint32_t bits{};std::memcpy(&bits,image.data()+scale_offset+43,4);
     assert(std::bit_cast<float>(bits)==1.0f/static_cast<float>(divisor));
     assert(std::memcmp(image.data()+scale_offset,original.data(),6)==0);
   }else assert(std::memcmp(image.data()+scale_offset,original.data(),original.size())==0);
   assert(image[caller_offset-1]==0xa5&&image[caller_offset+caller_bytes]==0xa5);
   assert(image[scale_offset-1]==0xa5&&image[scale_offset+original.size()]==0xa5);
 };
 run("PPSA28997","Il2cppUserAssemblies.prx",0,true,true); // production, no markers
 for(auto contents:{"","*","PPSA02929","PPSA289970"}){
   markers.clear();marker("diag-ps5-sons-native-fullscreen-scoped",contents);
   run("PPSA28997","Il2cppUserAssemblies.prx",0,true,true);
 }
 markers.clear();marker("diag-ps5-sons-native-fullscreen-scoped","PPSA28997");
 run("PPSA28997","/owned/game/Il2cppUserAssemblies.prx",0,true,true);
 for(auto title:{"","PPSA02929","PPSA03061","PPSA289970","CUSA00785"})
   run(title,"Il2cppUserAssemblies.prx",0,false,false);
 for(auto file:{"eboot.bin","Other.prx","Il2cppUserAssemblies.prx.other"})
   run("PPSA28997",file,0,false,false);
 for(auto pair:{std::pair{"half",2u},std::pair{"third",3u},std::pair{"sixth",6u}}){
   for(bool native:{false,true}){
     markers.clear();marker((std::string{"diag-ps5-render-scale-"}+pair.first+"-scoped").c_str(),"PPSA28997");
     if(native)marker("diag-ps5-sons-native-fullscreen-scoped","PPSA28997");
     run("PPSA28997","Il2cppUserAssemblies.prx",pair.second,true,true);
   }
 }
 for(bool native:{false,true}){
   markers.clear();marker("diag-ps5-render-scale-half-scoped","PPSA28997");
   marker("diag-ps5-render-scale-third-scoped","PPSA28997");
   if(native)marker("diag-ps5-sons-native-fullscreen-scoped","PPSA28997");
   run("PPSA28997","Il2cppUserAssemblies.prx",0,true,true);
 }
 // Each nonoverlapping signature is independently fail-closed. A bad caller
 // cannot prevent the previously selected scale, and bad scale cannot cause
 // caller policy to be silently overwritten by the scale callback.
 markers.clear();marker("diag-ps5-sons-native-fullscreen-scoped","PPSA28997");
 marker("diag-ps5-render-scale-third-scoped","PPSA28997");
 const auto selected=select("PPSA28997","Il2cppUserAssemblies.prx");assert(selected.prepare_private_image);
 seed();image[caller_offset]^=1;selected.prepare_private_image(image);
 assert(image[caller_offset+0x151]==0xc1&&image[scale_offset+6]==0xc5);
 seed();image[scale_offset]^=1;selected.prepare_private_image(image);
 assert(image[caller_offset+0x151]==0xc2&&image[scale_offset+6]==original[6]);
 // Production admission must remain active after a developer marker is parked.
 // Existing explicit scale remains independent of that admission.
 seed();markers.erase(std::string{root}+"diag-ps5-sons-native-fullscreen-scoped");
 selected.prepare_private_image(image);
 assert(image[caller_offset+0x151]==0xc2&&image[scale_offset+6]==0xc5);
}
'''.replace('PRESET_HEADER', (ROOT / 'src/executor/ps5_desktop/ps5_gameplay_preset.h').as_posix())
           .replace('RENDER_HEADER', render_header.as_posix()).replace('HEADER', HEADER.as_posix())
           .replace('MEMBER', member.group()).replace('CALLER', caller).replace('SCALE', scale)
           .replace('SELECTION', selection).replace('ORIGINAL', original))

    def test_exact_whole_consumer_scope_revision_and_one_byte(self):
        text = HEADER.read_text().split('namespace SonsNativeFullscreenCallerDetail {', 1)[1]
        signature = text.split('inline constexpr char Original[] =', 1)[1].split(';', 1)[0]
        raw = bytes(int(x, 16) for x in re.findall(r'\\x([0-9a-f]{2})', signature))
        self.assertEqual(len(raw), 521)
        self.assertEqual(hashlib.sha256(raw).hexdigest(), ORIGINAL_SHA)
        self.assertIn(ORIGINAL_SHA, text)
        self.assertEqual(raw[0x14f:0x152], bytes.fromhex('0f95c1'))
        self.execute(r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <vector>
#include "HEADER"
using namespace Lsx4::Ps5Desktop;
int main(){
 using namespace SonsNativeFullscreenCallerDetail;
 constexpr auto n=sizeof(Original)-1;
 std::vector<uint8_t> image(Offset+n+32,0xa5);
 std::memcpy(image.data()+Offset,Original,n);const auto control=image;
 auto patch=[&](auto title,auto file,bool on){
   return ConfigureSonsNativeFullscreenCaller(image,title,file,on);
 };
 assert(!patch("PPSA28997","Il2cppUserAssemblies.prx",false));assert(image==control);
 for(auto title:{"","PPSA289970","PPSA02929","PPSA03061","CUSA00785"}){
   assert(!patch(title,"Il2cppUserAssemblies.prx",true));assert(image==control);
 }
 for(auto file:{"","eboot.bin","Il2cppUserAssemblies.prx.other","dir/Il2cppUserAssemblies.prx"}){
   assert(!patch("PPSA28997",file,true));assert(image==control);
 }
 assert(!ConfigureSonsNativeFullscreenCaller({},"PPSA28997","Il2cppUserAssemblies.prx",true));
 assert(!ConfigureSonsNativeFullscreenCaller(std::span<uint8_t>{image}.first(Offset+n-1),
   "PPSA28997","Il2cppUserAssemblies.prx",true));assert(image==control);
 for(size_t i=0;i<n;++i){
   image[Offset+i]^=1;std::array<uint8_t,n> before{};
   std::memcpy(before.data(),image.data()+Offset,n);
   assert(!patch("PPSA28997","Il2cppUserAssemblies.prx",true));
   assert(std::memcmp(before.data(),image.data()+Offset,n)==0);image[Offset+i]^=1;
 }
 assert(image==control);assert(patch("PPSA28997","Il2cppUserAssemblies.prx",true));
 size_t changes=0;for(size_t i=0;i<image.size();++i)if(image[i]!=control[i]){
   ++changes;assert(i==Offset+0x151&&control[i]==0xc1&&image[i]==0xc2);
 }
 assert(changes==1);const auto patched=image;
 assert(!patch("PPSA28997","Il2cppUserAssemblies.prx",true));assert(image==patched);
}
'''.replace('HEADER', HEADER.as_posix()))

    def test_whole_consumer_fresh_queries_flags_events_and_real_native_registration(self):


        self.execute(native_execution.SonsNativeFullscreen().native_fixture() + r'''
struct ConsumerObservation {
 u32 current_width=1920,current_height=1080;int32_t current_mode=-1;
 u32 current_queries{},mode_queries{},set_calls{},resolver_calls{},events{},event_index{};
 u32 width{},height{},mode{};
 u64 refresh{},flags{},expected_output{},event_target{};
};
#define CO(member) offsetof(ConsumerObservation,member)
class ConsumerImage {
 static constexpr size_t Size=0x6400000,Object=0x6358000,Array=0x6359000,
   Obs=0x635a000,Event=0x635b000,Cookie=0x635c000,Wrapper=0x635e000;
 u8* p{};size_t cursor{};u64 current_function{},mode_function{},set_function{},event_function{};
 template<class T> void put(size_t off,T v){assert(off<=Size&&sizeof(v)<=Size-off);std::memcpy(p+off,&v,sizeof(v));}
 template<class T> T get(size_t off)const{T v;assert(off<=Size&&sizeof(v)<=Size-off);std::memcpy(&v,p+off,sizeof(v));return v;}
 void bytes(size_t off,const std::vector<u8>& code){assert(off<=Size&&code.size()<=Size-off);std::memcpy(p+off,code.data(),code.size());}
 u64 body(Code c){assert(cursor>=0x6350000&&cursor+c.b.size()<Object);auto at=cursor;bytes(at,c.b);cursor=(cursor+c.b.size()+15)&~size_t(15);return u64(p+at);}
 void redirect(size_t entry,u64 function){Code j;j.rax(function);j.op({0xff,0xe0});bytes(entry,j.b);}
 Code observed(){Code c;c.r10(u64(p+Obs));return c;}
 void stubs(){
   cursor=0x6350000;
   Code trap;trap.op({0xcc,0x0f,0x0b});auto fail=body(trap);
   for(size_t target:{0x34fc90u,0x34f1c0u,0x34d830u,0x369560u})redirect(target,fail);
   auto c=observed();c.check_stack(7,CO(expected_output));c.inc(CO(current_queries));
   c.load64(0,CO(current_width));c.op({0x48,0x89,0x07});c.rax(0x100000000ull);
   c.op({0x48,0x89,0x47,0x08,0xc3});current_function=body(c);
   c=observed();c.inc(CO(mode_queries));c.load32(0,CO(current_mode));c.op({0xc3});mode_function=body(c);
   c={};c.op({0x9c,0x41,0x5b});c.r10(u64(p+Obs)); // Observe entry EFLAGS before any flag-changing stub op.
   c.store64(11,CO(flags));c.check_stack(1,CO(expected_output));c.inc(CO(set_calls));
   c.store32(7,CO(width));c.store32(6,CO(height));c.store32(2,CO(mode));
   c.op({0x48,0x8b,0x01});c.store64(0,CO(refresh));c.op({0xc3});set_function=body(c);
   c=observed();c.inc(CO(events));c.store32(6,CO(event_index));c.store64(7,CO(event_target));
   c.op({0xc3});event_function=body(c);
   // Cold-cache resolution is exact-pointer classified within THIS owned image.
   // Unknown names trap instead of dereferencing caller-controlled strings.
   c=observed();c.inc(CO(resolver_calls));
   const std::array<u64,3> strings{u64(p+0x5495993),u64(p+0x54c15bc),u64(p+0x54a3032)};
   const std::array<u64,3> targets{current_function,mode_function,set_function};
   for(unsigned i=0;i<3;++i){
     c.rax(strings[i]);c.op({0x48,0x39,0xc7});auto next=c.jcc(0x85);
     c.rax(targets[i]);c.op({0xc3});c.target(next);
   }
   c.op({0xcc,0x0f,0x0b});redirect(0x34fc90,body(c));
 }
public:
 ConsumerImage(){p=static_cast<u8*>(VirtualAlloc(nullptr,Size,MEM_COMMIT|MEM_RESERVE,PAGE_EXECUTE_READWRITE));assert(p);}
 ~ConsumerImage(){assert(VirtualFree(p,0,MEM_RELEASE));}
 ConsumerObservation run(bool patched,int32_t current_mode,u32 width,u32 height,int32_t index=0,
     bool warm=true,bool event=true,u32 current_width=1920,u32 current_height=1080,bool list=true){
   using namespace SonsNativeFullscreenCallerDetail;
   std::memcpy(p+Offset,Original,sizeof(Original)-1);
   if(patched)assert(ConfigureSonsNativeFullscreenCaller({p,Size},"PPSA28997","Il2cppUserAssemblies.prx",true));
   std::memset(p+Object,0,0x5000);ConsumerObservation o;
   o.current_mode=current_mode;o.current_width=current_width;o.current_height=current_height;put(Obs,o);
   put(Object+0x30,list?u64(p+Array):u64(0));put(Array+0x18,u64(3));
   for(unsigned i=0;i<3;++i){put(Array+0x20+i*16,width);put(Array+0x24+i*16,height);put(Array+0x28+i*16,u64(0x100000000));}
   put(0x5d21bb0,u64(p+Cookie));put(Cookie,u64(0xa55a5aa5feedbeef));stubs();
   put(0x628ab18,warm?current_function:0);put(0x628ab00,warm?mode_function:0);put(0x628ab20,warm?set_function:0);
   put(Object+0x18,event?u64(p+Event):u64(0));put(Event+0x18,event_function);
   put(Event+0x28,u64(p+Cookie));put(Event+0x40,u64(p+Obs));
   Code w;w.op({0x56,0x57,0x48,0x83,0xec,0x08});w.r10(u64(p+Obs));
   w.op({0x48,0x8d,0x84,0x24});w.d(u32(-0x50));w.store64(0,CO(expected_output));
   w.op({0x48,0xbf});w.q(u64(p+Object));w.op({0xbe});w.d(u32(index));w.rax(u64(p+Offset));
   w.op({0xff,0xd0,0x48,0x83,0xc4,0x08,0x5f,0x5e,0xc3});bytes(Wrapper,w.b);
   FlushInstructionCache(GetCurrentProcess(),p,Size);reinterpret_cast<void(*)()>(p+Wrapper)();
   o=get<ConsumerObservation>(Obs);if(o.events)assert(o.event_target==u64(p+Obs));return o;
 }
};
int main(){
 ConsumerImage consumer;NativeImage native_image;
 for(bool warm:{false,true})for(bool event:{false,true})for(int32_t mode:{-1,0,1,2,3})
 for(auto shape:{std::pair{640u,360u},std::pair{960u,540u},std::pair{1280u,720u},std::pair{1920u,1080u}}){
   auto [w,h]=shape;
   // Keep current resolution distinct even for the unchanged 1080p control.
   const u32 current_w=w==1920?3840:1920,current_h=w==1920?2160:1080;
   auto old=consumer.run(false,mode,w,h,1,warm,event,current_w,current_h);
   auto now=consumer.run(true,mode,w,h,1,warm,event,current_w,current_h);
   assert(old.set_calls==1&&now.set_calls==1);
   assert(old.width==w&&old.height==h&&now.width==w&&now.height==h);
   assert(old.mode==u32(mode==0||mode==1?1:3)&&now.mode==1);
   assert(old.refresh==0x100000000ull&&now.refresh==old.refresh);
   assert(old.current_queries==1&&now.current_queries==old.current_queries);
   assert(old.mode_queries==u32(mode==0?1:2)&&now.mode_queries==old.mode_queries);
   assert(old.resolver_calls==u32(warm?0:3)&&now.resolver_calls==old.resolver_calls);
   assert(old.events==u32(event)&&now.events==old.events);
   if(event)assert(old.event_index==1&&now.event_index==old.event_index);
   assert((old.flags&0xcd5u)==(now.flags&0xcd5u)); // All defined arithmetic/status EFLAGS + DF.
   // Connect the ACTUAL captured call arguments to the ACTUAL native routine,
   // not a C++ rewrite of its admission. New policy reaches full registration.
   if(w<1920)native(native_image.run(true,now.width,now.height,now.mode),w,h);
   if(w<1920&&old.mode==3){
     auto metadata=native_image.run(true,old.width,old.height,old.mode);
     assert(metadata.success&&!metadata.o.allocations&&!metadata.o.attributes&&!metadata.o.registrations);
   }
 }
 // Same width but changed height performs TWO fresh current-resolution queries.
 for(bool warm:{false,true})for(bool patched:{false,true}){
   auto r=consumer.run(patched,-1,960,540,0,warm,true,960,1080);
   assert(r.current_queries==2&&r.mode_queries==2&&r.set_calls==1);
 }
 // Existing same-resolution, null-list and full signed index guards are intact.
 for(bool patched:{false,true}){
   auto same=consumer.run(patched,-1,960,540,0,false,true,960,540);
   assert(same.current_queries==2&&!same.mode_queries&&!same.set_calls&&!same.events);
   for(int32_t index:{-1,3,0x7fffffff}){
     auto r=consumer.run(patched,-1,960,540,index,false);
     assert(!r.current_queries&&!r.mode_queries&&!r.set_calls&&!r.resolver_calls&&!r.events);
   }
   auto null=consumer.run(patched,-1,960,540,0,false,true,1920,1080,false);
   assert(!null.current_queries&&!null.mode_queries&&!null.set_calls&&!null.resolver_calls&&!null.events);
 }
}
''')


if __name__ == '__main__':
    unittest.main()
