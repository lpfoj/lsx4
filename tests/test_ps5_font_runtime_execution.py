"""Run the production PS5 font dispatcher against real FreeType and a bounded guest arena.

Optional host dependency: PS5_FONT_TEST_FT_ROOT (source), PS5_FONT_TEST_FT_LIB
(built static library), PS5_FONT_TEST_FACE (real OTF/TTF fixture). Missing dependencies
are explicit skips, never reported as font correctness proof.
"""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT=Path(__file__).resolve().parents[1]


class FontRuntime(unittest.TestCase):
    def test_real_face_lifetime_metrics_and_rejections(self):
        ft=os.environ.get('PS5_FONT_TEST_FT_ROOT')
        lib=os.environ.get('PS5_FONT_TEST_FT_LIB')
        fixture=os.environ.get('PS5_FONT_TEST_FACE')
        if not all((ft,lib,fixture)):
            self.skipTest('real FreeType host library and font fixture required')
        compiler,env,msvc=compiler_command()
        source=r'''
#include <algorithm>
#include <array>
#include <cassert>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cstdint>
#include <fstream>
#include <limits>
#include <map>
#include <memory>
#include <mutex>
#include <ranges>
#include <span>
#include <string_view>
#include <vector>
#include <ft2build.h>
#include FT_FREETYPE_H
namespace Lsx4::Translation {struct HleBridgeRequest {
 std::array<uint64_t,6> integer_arguments{};std::array<uint64_t,8> floating_arguments{};uint64_t guest_stack{};
};}
constexpr unsigned LSX4_PS5_GUEST_READ=1,LSX4_PS5_GUEST_WRITE=2;
struct {std::mutex mutex;} g_runtime;
struct Range {uint64_t address;size_t size;bool owned;};std::vector<Range> ranges;
bool HasAccessLocked(uint64_t p,uint64_t n,unsigned){for(auto r:ranges)if(p>=r.address&&p-r.address<=r.size&&n<=r.size-(p-r.address))return true;return false;}
template<class T> uint64_t mapped(T&v){auto p=reinterpret_cast<uint64_t>(&v);ranges.push_back({p,sizeof(v),false});return p;}
bool TryReadGuestBytes(uint64_t p,void*out,size_t n){if(!HasAccessLocked(p,n,1))return false;std::memcpy(out,reinterpret_cast<void*>(p),n);return true;}
bool TryWriteGuestBytes(uint64_t p,const void*in,size_t n){if(!HasAccessLocked(p,n,2))return false;std::memcpy(reinterpret_cast<void*>(p),in,n);return true;}
bool TryWriteGuestU64(uint64_t p,uint64_t v){return TryWriteGuestBytes(p,&v,8);}
template<class T> bool TryReadGuestValue(uint64_t p,T&v){return TryReadGuestBytes(p,&v,sizeof(v));}
uint64_t OrbisError(uint32_t v){return static_cast<uint64_t>(static_cast<int64_t>(static_cast<int32_t>(v)));}
bool TryAllocateLibcHeap(uint64_t n,uint64_t,uint64_t&out,uint64_t){auto*p=std::malloc(n);if(!p)return false;out=reinterpret_cast<uint64_t>(p);ranges.push_back({out,static_cast<size_t>(n),true});return true;}
void FreeLibcHeap(uint64_t p,uint64_t){auto at=std::find_if(ranges.begin(),ranges.end(),[&](auto r){return r.address==p&&r.owned;});assert(at!=ranges.end());std::free(reinterpret_cast<void*>(p));ranges.erase(at);}
''' + '#include "'+(ROOT/'src/executor/ps5_desktop/font_runtime.inl').as_posix()+'"\n'+r'''
int main(int argc,char**argv){assert(argc==2);
 std::ifstream file(argv[1],std::ios::binary);std::vector<unsigned char> bytes((std::istreambuf_iterator<char>(file)),{});
 assert(bytes.size()>1024);auto data=reinterpret_cast<uint64_t>(bytes.data());ranges.push_back({data,bytes.size(),false});
 using Request=Lsx4::Translation::HleBridgeRequest;Request request;uint64_t result;
 std::array<uint64_t,8> stack{},memory{};uint64_t library=0,face=0,clone=0;
 request.guest_stack=mapped(stack);const auto descriptor=mapped(memory),libraryOut=mapped(library),faceOut=mapped(face),cloneOut=mapped(clone);
 auto call=[&](std::string_view nid){result=~0ULL;assert(TryGuestFontOperation(nid,request,result));return result;};
 assert(!TryGuestFontOperation("unknown",request,result));
 request.integer_arguments={descriptor,data,static_cast<uint64_t>(bytes.size()),0,0,0};assert(call("whrS4oksXc4")==0);assert((memory[0]&0xffff)==1&&memory[1]==data);
 request.integer_arguments={};const auto selection=call("oM+XCzVG3oM");assert(selection);
 request.integer_arguments={descriptor,selection,0,libraryOut,0,0};assert(call("n590hj5Oe-k")==0&&library);
 request.integer_arguments={library,data,static_cast<uint64_t>(bytes.size()),0,faceOut,0};assert(call("KXUpebrFk1U")==0&&face);
 assert(g_ps5_fonts.objects.at(face)->face);assert(g_ps5_fonts.objects.at(face)->bytes==bytes);
 // The face owns a copy; mutating/freeing the guest original cannot corrupt it.
 std::fill(bytes.begin(),bytes.end(),0);
 request.integer_arguments={face,0,cloneOut,0,0,0};assert(call("JzCH3SCFnAU")==0&&clone&&clone!=face);
 Ps5FontMetrics metrics;const auto metricsOut=mapped(metrics);
 request.integer_arguments={face,'A',metricsOut,0,0,0};assert(call("L97d+3OgMlE")==0&&metrics.width>0&&metrics.advance>0);
 const auto originalAdvance=metrics.advance;
 request.integer_arguments={face,0,0,0,0,0};float size=32;uint32_t bits;std::memcpy(&bits,&size,4);request.floating_arguments[0]=bits;request.floating_arguments[1]=bits;assert(call("N1EBMeGhf7E")==0);
 request.integer_arguments={face,'A',metricsOut,0,0,0};assert(call("L97d+3OgMlE")==0&&metrics.advance>originalAdvance);
 request.integer_arguments={face,'A',1,0,0,0};assert(call("L97d+3OgMlE")!=0);
 std::array<unsigned char,64*64> pixels{};const auto pixelsAddress=mapped(pixels);Ps5FontSurface surface{};const auto surfaceAddress=mapped(surface);
 request.integer_arguments={surfaceAddress,pixelsAddress,64,1,64,64};assert(call("gdUCnU0gHdI")==0);
 float xpos=10,ypos=30;std::memcpy(&bits,&xpos,4);request.floating_arguments[0]=bits;std::memcpy(&bits,&ypos,4);request.floating_arguments[1]=bits;
 request.integer_arguments={face,'A',surfaceAddress,metricsOut,0,0};assert(call("3G4zhgKuxE8")==0);assert(std::count_if(pixels.begin(),pixels.end(),[](auto v){return v!=0;})>10);
 const auto before=pixels;request.integer_arguments[4]=1;assert(call("3G4zhgKuxE8")!=0&&pixels==before);
 surface.buffer=1;request.integer_arguments[4]=0;assert(call("3G4zhgKuxE8")!=0&&pixels==before);
 // Complete-range validation rejects partial and unmapped font data, without publication.
 uint64_t badHandle=0;const auto badOut=mapped(badHandle);const auto count=g_ps5_fonts.objects.size();
 request.integer_arguments={library,data,static_cast<uint64_t>(bytes.size()+1),0,badOut,0};assert(call("KXUpebrFk1U")!=0&&badHandle==0&&g_ps5_fonts.objects.size()==count);
 request.integer_arguments={library,data,static_cast<uint64_t>(bytes.size()),0,badOut,0};assert(call("KXUpebrFk1U")!=0&&badHandle==0); // malformed font
 request.integer_arguments={libraryOut,0,0,0,0,0};assert(call("FXP359ygujs")!=0&&library); // outstanding faces
 request.integer_arguments={face,0,0,0,0,0};assert(call("vzHs3C8lWJk")==0);assert(call("vzHs3C8lWJk")!=0);
 request.integer_arguments={clone,'A',metricsOut,0,0,0};assert(call("L97d+3OgMlE")==0); // independent instance
 request.integer_arguments={clone,0,0,0,0,0};assert(call("vzHs3C8lWJk")==0);
 request.integer_arguments={libraryOut,0,0,0,0,0};assert(call("FXP359ygujs")==0&&library==0);
 ResetGuestFonts();assert(g_ps5_fonts.objects.empty()&&!g_ps5_fonts.engine);
 for(auto r:ranges)if(r.owned)std::free(reinterpret_cast<void*>(r.address));
}
'''
        with tempfile.TemporaryDirectory(prefix='lsx4-font-test-') as directory:
            cpp=Path(directory)/'font.cpp'; exe=Path(directory)/'font.exe'
            cpp.write_text(source,encoding='utf-8')
            if msvc:
                args=['/std:c++latest','/MD',f'/I{Path(ft)/"include"}',str(cpp),str(lib),f'/Fe:{exe}']
            else:
                args=['-std=c++23',f'-I{Path(ft)/"include"}',str(cpp),str(lib),'-o',str(exe)]
            compiled=subprocess.run(compiler+args,cwd=directory,env=env,capture_output=True,text=True)
            self.assertEqual(compiled.returncode,0,compiled.stdout+compiled.stderr)
            ran=subprocess.run([str(exe),fixture],cwd=directory,capture_output=True,text=True)
            self.assertEqual(ran.returncode,0,ran.stdout+ran.stderr)


if __name__=='__main__':unittest.main()
