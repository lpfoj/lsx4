"""Execute equation-proven R8 microtiles and the ACTUAL production transform.

No renderer, guest, device or Vulkan execution. A focused NDK -S test separately
checks the exact widths of mapped-side accesses; host byte oracles alone are not
evidence about ARM mapped-memory access instructions or whole-game throughput.
"""
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT/'src/executor/ps5_desktop'


def preamble(counted=False):
    code = '#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+(BASE/'agc_video_scanout.h').as_posix()+'"\n'
    code += '#include <cassert>\n#include <vector>\n#include <atomic>\n'
    if counted:
        code += ('#define Gen5R8MicrotileToLinear OriginalR8ToLinear\n'
                 '#define Gen5R8MicrotileToTiled OriginalR8ToTiled\n')
    code += '#include "'+(BASE/'gen5_r8_microtile.h').as_posix()+'"\n'
    if counted:
        code += r'''
#undef Gen5R8MicrotileToLinear
#undef Gen5R8MicrotileToTiled
std::atomic<unsigned> microtiles{};
namespace Lsx4::Ps5Desktop {
void Gen5R8MicrotileToLinear(const uint8_t*s,uint8_t*d,size_t stride) {
 ++microtiles;OriginalR8ToLinear(s,d,stride);
}
void Gen5R8MicrotileToTiled(const uint8_t*s,uint8_t*d,size_t stride) {
 ++microtiles;OriginalR8ToTiled(s,d,stride);
}
}
'''
    return code + r'''
using namespace Lsx4::Ps5Desktop;
inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}
inline int __builtin_popcount(unsigned v){return std::popcount(v);}
'''


def functions(parallel=False):
    text = (BASE/'vulkan_presenter.cpp').read_text(encoding='utf-8')
    pattern = execution.block(text, 'bool GetGen5SwizzlePattern(')
    transform = execution.block(text, 'bool TransformGen5GuestImage(')
    if not parallel:
        return '#define LSX4_PS5_DESKTOP_PATH 1\n'+pattern+'\n'+transform
    role = (BASE/'scoped_transform_worker_role.h').as_posix()
    pool = (BASE/'ps5_parallel_work.h').read_text(encoding='utf-8')
    pool = pool.replace('#include <unistd.h>', '#include <string_view>\n'
        '#define F_OK 0\nint access(const char*p,int){return '
        'std::string_view(p).ends_with("diag-ps5-transform-reserved-shares")?0:-1;}\n')
    pool = pool.replace('"executor/ps5_desktop/scoped_transform_worker_role.h"', '"'+role+'"')
    return '#define LSX4_PS5_DESKTOP_PATH 1\n'+pool+'\n'+pattern+r'''
std::atomic<unsigned> parallel_bands{};
std::vector<unsigned> visited_rows;
template<class Body> void Split(unsigned count,unsigned granule,Body&& body) {
 visited_rows.assign(count,0);parallel_bands=0;
 Ps5ParallelWork::Instance().For(count,4,granule,[&](unsigned first,unsigned last) {
  ++parallel_bands;
  for(unsigned row=first;row<last;++row)++visited_rows[row];
  body(first,last);
 });
}
#define LSX4_PS5_SPLIT_ROWS(n,g,b) Split(n,g,b)
''' + transform + '\n#undef LSX4_PS5_SPLIT_ROWS\n' + transform.replace(
        'TransformGen5GuestImage(', 'SerialTransform(')


class R8Microtile(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_equation_proof_and_32_actual_microtile_byte_oracles(self):
        self.execute(preamble() + r'''
int main() {
 const auto& equation=*AgcNativeSwizzleEquation(24,1);
 std::array<uint32_t,16> xm{},ym{};
 for(unsigned bit=0;bit<16;++bit){xm[bit]=equation[bit]&4095;ym[bit]=(equation[bit]>>12)&4095;}
 for(unsigned slice:{0u,1u,8u,63u,255u}) {
  const auto term=AgcNativeSwizzleTerm(equation,slice,24);
  assert(Gen5R8MicrotileEquationProven(xm,ym,16,65536,8,8,term));
  assert(!Gen5R8MicrotileEquationProven(xm,ym,16,65536,8,8,term|1));
 }
 for(unsigned bit=0;bit<16;++bit)for(bool x:{false,true}) {
  auto a=xm,b=ym;(x?a:b)[bit]^=1;
  assert(!Gen5R8MicrotileEquationProven(a,b,16,65536,8,8,0));
 }
 assert(!Gen5R8MicrotileEquationProven(xm,ym,15,65536,8,8,0));
 assert(!Gen5R8MicrotileEquationProven(xm,ym,16,32768,8,8,0));
 assert(!Gen5R8MicrotileEquationProven(xm,ym,16,65536,7,8,0));
 // 32 nontrivial native CPU cases, both directions, source/dest canaries and
 // independently computed equation addresses (not a copied permutation table).
 for(unsigned trial=0;trial<32;++trial) {
  alignas(16) std::array<uint8_t,16+7> tiled{};
  alignas(16) std::array<uint8_t,640*4+16> linear,expected;
  linear.fill(0xc7);expected=linear;
  for(unsigned i=0;i<16;++i)tiled[i+3]=uint8_t(i*31+trial*19);
  for(unsigned y=0;y<4;++y)for(unsigned x=0;x<4;++x) {
   const auto offset=AgcNativeSwizzleTerm(equation,x,0)^AgcNativeSwizzleTerm(equation,y,12);
   assert(offset<16);expected[8+y*640+x]=tiled[3+offset];
  }
  Gen5R8MicrotileToLinear(tiled.data()+3,linear.data()+8,640);
  assert(linear==expected);
  auto restored=tiled;std::fill(restored.begin()+3,restored.begin()+19,0xa5);
  Gen5R8MicrotileToTiled(linear.data()+8,restored.data()+3,640);
  assert(restored==tiled);
 }
}
''')

    def test_actual_transform_twenty_shapes_layout_gates_edges_and_dirty_padding(self):
        self.execute(preamble(True) + functions() + r'''
void Case(unsigned mode,unsigned b,bool native,unsigned w,unsigned h,unsigned slice,
          bool to,bool materialize,bool local,unsigned misalign) {
 std::array<uint32_t,16> xm{},ym{};unsigned bits{},block{};
 assert(GetGen5SwizzlePattern(mode,b,xm,ym,bits,block,native));
 const unsigned n=std::countr_zero(block/b),bw=1u<<((n+1)/2),bh=1u<<(n/2);
 const size_t guest=size_t((w+bw-1)/bw)*((h+bh-1)/bh)*block,linear=size_t(w)*h*b;
 const size_t in=to?guest:linear,out=to?linear:guest;
 const size_t src_offset=to?19:16+misalign,dst_offset=to?16+misalign:19;
 std::vector<uint8_t> source(in+64),actual(out+64,0xc7),oracle=actual;
 uint32_t state=0x137;for(auto&v:source){state=state*1664525+1013904223;v=state>>24;}
 const auto input=std::span<const uint8_t>(source).subspan(src_offset,in);
 const auto dst=std::span<uint8_t>(actual).subspan(dst_offset,out);
 const auto ref=std::span<uint8_t>(oracle).subspan(dst_offset,out);
 g_gen5_r8_microtile_to_linear_admitted_images=0;
 g_gen5_r8_microtile_to_tiled_admitted_images=0;
 microtiles=0;
 assert(TransformGen5GuestImage(to,input,ref,mode,w,h,b,native,slice,materialize,false,local,false,false,false));
 assert(microtiles==0); // old/default path does not silently opt in
 assert(g_gen5_r8_microtile_to_linear_admitted_images==0&&g_gen5_r8_microtile_to_tiled_admitted_images==0);
 assert(TransformGen5GuestImage(to,input,dst,mode,w,h,b,native,slice,materialize,false,local,false,false,true));
 assert(actual==oracle); // ALL bytes, dirty macro/edge padding and outer canaries
 const bool eligible=native&&mode==24&&b==1&&w>=128&&h>=4&&w%4==0&&
   (misalign==0||(!to&&materialize));
 assert((microtiles!=0)==eligible);
 // The actual low-native scene is below traversal blocking's width512 gate.
 // Its unblocked 320-column loop crosses x256 only BETWEEN complete tiles:
 // 80*45 native 4x4 tiles, with cached AND existing staged reverse sources.
 if(w==320&&h==180&&eligible)assert(microtiles==80u*45u);
 assert(g_gen5_r8_microtile_to_linear_admitted_images==(eligible&&to?1u:0u));
 assert(g_gen5_r8_microtile_to_tiled_admitted_images==(eligible&&!to?1u:0u));
 const auto before=actual;
 if(in) {
  microtiles=0;
  assert(!TransformGen5GuestImage(to,input.first(in-1),dst,mode,w,h,b,native,slice,materialize,false,local,false,false,true));
  assert(actual==before&&microtiles==0);
 }
 if(out) {
  microtiles=0;
  assert(!TransformGen5GuestImage(to,input,dst.first(out-1),mode,w,h,b,native,slice,materialize,false,local,false,false,true));
  assert(actual==before&&microtiles==0);
 }
}
int main() {
 const std::array<std::pair<unsigned,unsigned>,26> shapes{{
  {0,0},{1,1},{3,3},{4,4},{5,7},{13,7},{511,129},{512,127},{512,128},{513,129},
  {516,259},{640,360},{960,540},{1024,512},{1025,259},{1280,720},{1920,1080},
  {3840,2160},{4100,77},{8192,4},{124,4},{127,5},{128,4},{132,259},{320,180},{324,181}}};
 for(auto[w,h]:shapes)for(unsigned slice:{0u,63u})for(bool to:{false,true})
 for(bool materialize:{false,true})for(unsigned misalign:{0u,1u})
  Case(24,1,true,w,h,slice,to,materialize,true,misalign);
 // Extra actual-scene slice XORs; the normal matrix already covers 0/63,
 // dirty macro padding, canaries, pointer misalignment and both directions.
 for(unsigned slice:{1u,8u,255u})for(bool to:{false,true})
 for(bool materialize:{false,true})for(unsigned misalign:{0u,1u})
  Case(24,1,true,320,180,slice,to,materialize,true,misalign);
 // All twenty existing mode/BPP shapes retain the old result. Non-native
 // equations also stay on the fallback, even when the selector is requested.
 for(unsigned mode:{5u,9u,24u,27u})for(unsigned b:{1u,2u,4u,8u,16u})
 for(bool native:{false,true})for(bool to:{false,true})
  Case(mode,b,native,516,259,7,to,!to,true,0);
 // The old cache-local-OFF readback staging can start a band on a non-4 row;
 // that whole band must retain the original path, without changed staging.
 for(bool to:{false,true})Case(24,1,true,1920,1080,8,to,true,false,0);
}
''')

    def test_actual_parallel_1920x1080_r8_all_bytes_and_exact_row_coverage(self):
        self.execute(preamble(True) + functions(True) + r'''
int main() {
 const unsigned w=1920,h=1080;const size_t linear=size_t(w)*h;
 const size_t guest=size_t((w+255)/256)*((h+255)/256)*65536;
 for(unsigned slice:{0u,1u,8u,63u})for(bool to:{false,true})for(bool materialize:{false,true}) {
  const size_t in=to?guest:linear,out=to?linear:guest;
  std::vector<uint8_t> source(in+64),actual(out+64,0xc7),oracle=actual;
  uint32_t state=19;for(auto&v:source){state=state*1664525+1013904223;v=state>>24;}
  const auto input=std::span<const uint8_t>(source).subspan(to?19:16,in);
  const auto dst=std::span<uint8_t>(actual).subspan(to?16:19,out);
  const auto ref=std::span<uint8_t>(oracle).subspan(to?16:19,out);
  assert(SerialTransform(to,input,ref,24,w,h,1,true,slice,materialize,false,true,false,false,false));
  microtiles=0;
  g_gen5_r8_microtile_to_linear_admitted_images=0;
  g_gen5_r8_microtile_to_tiled_admitted_images=0;
  assert(TransformGen5GuestImage(to,input,dst,24,w,h,1,true,slice,materialize,false,true,false,false,true));
  assert(actual==oracle);assert(microtiles==size_t(w/4)*(h/4));
  assert(g_gen5_r8_microtile_to_linear_admitted_images==(to?1u:0u));
  assert(g_gen5_r8_microtile_to_tiled_admitted_images==(to?0u:1u));
  assert(parallel_bands==4);assert(visited_rows.size()==h);
  for(auto visits:visited_rows)assert(visits==1);
 }
}
''')

    def test_non_ps5_signature_and_converter_keep_the_original_fourteen_arguments(self):
        text=(BASE/'vulkan_presenter.cpp').read_text(encoding='utf-8')
        funcs='\n'.join(execution.block(text,name) for name in (
            'bool GetGen5SwizzlePattern(','bool TransformGen5GuestImage('))
        self.execute(preamble()+'\n#undef LSX4_PS5_DESKTOP_PATH\n#include <type_traits>\n'+funcs+r'''
using Legacy=bool(*)(bool,std::span<const uint8_t>,std::span<uint8_t>,unsigned,
 unsigned,unsigned,unsigned,bool,unsigned,bool,bool,bool,bool,bool);
static_assert(std::is_same_v<decltype(&TransformGen5GuestImage),Legacy>);
int main(){
 std::vector<uint8_t> tiled(65536,0xc7),linear(16*16);
 for(size_t i=0;i<linear.size();++i)linear[i]=uint8_t(i*17+3);
 auto snapshot=tiled;
 assert(TransformGen5GuestImage(false,linear,tiled,24,16,16,1,true));
 std::vector<uint8_t> restored(linear.size());
 assert(TransformGen5GuestImage(true,tiled,restored,24,16,16,1,true));
 assert(restored==linear);
 assert(g_gen5_r8_microtile_to_linear_admitted_images==0&&g_gen5_r8_microtile_to_tiled_admitted_images==0);
}
''')

    def test_aarch64_actual_mapped_accesses_are_four_aligned_32bit_instructions(self):
        candidates=[]
        for name in ('ANDROID_NDK_ROOT','ANDROID_NDK_HOME'):
            if os.environ.get(name):
                candidates.append(Path(os.environ[name]))
        candidates.append(Path(os.environ.get('LOCALAPPDATA',''))/'Android/Sdk/ndk/29.0.14206865')
        compiler=next((p/'toolchains/llvm/prebuilt/windows-x86_64/bin/aarch64-linux-android26-clang++.cmd'
                       for p in candidates if
                       (p/'toolchains/llvm/prebuilt/windows-x86_64/bin/aarch64-linux-android26-clang++.cmd').is_file()),None)
        if compiler is None:
            self.skipTest('NDK AArch64 compiler required for mapped-access instruction-width proof')
        with tempfile.TemporaryDirectory(prefix='lsx4-r8-access-') as directory:
            assembly=Path(directory)/'probe.s'
            result=subprocess.run([str(compiler),'-std=c++20','-O2','-S','-I',str(ROOT/'src'),
                str(ROOT/'tests/ps5_r8_microtile_access_probe.cpp'),'-o',str(assembly)],
                capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)
            text=assembly.read_text(encoding='utf-8')
            for name,operation in (('R8ForwardAccess','str'),('R8ReverseAccess','ldr')):
                body=text.split(name+':',1)[1].split('.Lfunc_end',1)[0]
                accesses=[line.strip() for line in body.splitlines()
                          if re.match(r'\s*'+operation+r'\s',line)]
                self.assertEqual(len(accesses),4,body)
                for access in accesses:
                    self.assertRegex(access,r'^'+operation+r'\s+w\d+,',body)
                self.assertNotRegex(body,r'\bbl\s',body)


if __name__=='__main__':unittest.main()
