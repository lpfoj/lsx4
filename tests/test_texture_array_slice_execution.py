"""Execute the actual image slice resolver against array-view byte spans."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.test_exact_snapshot_retry_execution import block
from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT=Path(__file__).resolve().parents[1]

class TextureArraySliceTests(unittest.TestCase):
    def execute(self, assertions):
        text=(ROOT/'funnel-arm/src/video_core/texture_cache/image_info.cpp').read_text()
        function=block(text,'s32 ImageInfo::SliceOf(')
        source=r'''
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdio>
using u32=std::uint32_t;using u64=std::uint64_t;using s32=std::int32_t;
struct Dim {u32 width,height;};
struct ImageInfo {
 u32 type=2,format=1,pitch=128;struct {u32 height=128;} size;
 struct {u32 levels=1,layers=1;} resources;
 struct Mip {u32 size=0,pitch=128,height=128,offset=0;};
 std::array<Mip,16> mips_layout{};u64 guest_address=0x200000000ULL;u32 guest_size=0;
 bool IsCompatible(const ImageInfo& rhs)const{return format==rhs.format;}
 Dim BlockDim()const{return {pitch,size.height};}
 s32 SliceOf(const ImageInfo& info,s32 mip)const;
};
'''+function+r'''
constexpr u32 stride=128*128*8;
ImageInfo parent(){ImageInfo i;i.resources.layers=16;i.guest_size=16*stride;i.mips_layout[0].size=i.guest_size;return i;}
ImageInfo child(const ImageInfo& p,u32 first,u32 count){auto i=p;i.resources.layers=count;i.guest_address+=u64(first)*stride;i.guest_size=count*stride;i.mips_layout[0].size=i.guest_size;return i;}
#define CHECK(x) do{if(!(x)){std::fprintf(stderr,"line %d: %s\n",__LINE__,#x);return 1;}}while(0)
int main(){auto p=parent();
'''+assertions+'\n}\n'
        command,env,msvc=compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-array-slice-') as directory:
            cpp=Path(directory)/'test.cpp';exe=Path(directory)/'test.exe';cpp.write_text(source)
            args=[str(cpp),f'/Fe:{exe}'] if msvc else [str(cpp),'-o',str(exe)]
            built=subprocess.run(command+args,cwd=directory,env=env,capture_output=True,text=True,timeout=60)
            self.assertEqual(built.returncode,0,built.stdout+built.stderr)
            run=subprocess.run([str(exe)],capture_output=True,text=True,timeout=10)
            self.assertEqual(run.returncode,0,run.stdout+run.stderr)

    def test_two_layer_view_uses_layer_offset_not_view_count(self):
        self.execute('auto c=child(p,4,2);CHECK(c.SliceOf(p,0)==4);')

    def test_six_face_view_can_begin_after_eight_padded_layers(self):
        self.execute('auto c=child(p,8,6);CHECK(c.SliceOf(p,0)==8);')

    def test_single_layer_and_exact_end_views_keep_correct_offsets(self):
        self.execute('for(u32 n=0;n<16;++n){auto c=child(p,n,1);CHECK(c.SliceOf(p,0)==s32(n));}auto c=child(p,10,6);CHECK(c.SliceOf(p,0)==10);')

    def test_full_view_must_fit_remaining_mip(self):
        self.execute('auto c=child(p,12,6);CHECK(c.SliceOf(p,0)==-1);c=child(p,16,2);CHECK(c.SliceOf(p,0)==-1);')

    def test_unaligned_and_incompatible_views_still_reject(self):
        self.execute('auto c=child(p,4,2);++c.guest_address;CHECK(c.SliceOf(p,0)==-1);c=child(p,4,2);c.type=3;CHECK(c.SliceOf(p,0)==-1);c.type=p.type;c.format=9;CHECK(c.SliceOf(p,0)==-1);c.format=p.format;c.pitch=64;CHECK(c.SliceOf(p,0)==-1);')

    def test_mip_offset_is_removed_before_array_layer_offset(self):
        self.execute('p.resources.levels=3;p.mips_layout[2]={16*stride/16,32,32,0x280000};auto c=child(p,0,2);c.pitch=c.size.height=32;c.guest_size=2*stride/16;c.guest_address=p.guest_address+p.mips_layout[2].offset+4*stride/16;CHECK(c.SliceOf(p,2)==4);')

if __name__=='__main__':unittest.main()
