"""New GPU addressing compared with the unchanged LSX4 CPU converter."""
from pathlib import Path
import hashlib
import json
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
NATIVE = ROOT / 'src/executor/ps5_desktop'


def oracle_source():
    text = (NATIVE / 'vulkan_presenter.cpp').read_text()
    return '\n'.join(support.block(text, name) for name in (
        'bool GetGen5SwizzlePattern(', 'bool TransformGen5GuestImage(', 'bool UploadAgcSampledMipZero(')
    )


class PatternDetile(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def prefix(self):
        return ('#define LSX4_PS5_DESKTOP_PATH 1\n#include "' +
                (NATIVE / 'gen5_fresh_upload.h').as_posix() + '"\n#include "' +
                (NATIVE / 'agc_video_scanout.h').as_posix() + '"\n#include "' +
                (NATIVE / 'gen5_r8_microtile.h').as_posix() + '"\n' + r'''
#include <cassert>
#include <cstring>
#include <vector>
inline int __builtin_ctz(unsigned n){return std::countr_zero(n);}
inline int __builtin_popcount(unsigned n){return std::popcount(n);}
using namespace Lsx4::Ps5Desktop;
''' + oracle_source())

    def test_every_byte_arrays_and_padding_against_original_cpu(self):
        self.execute(self.prefix() + r'''
int main(){
 for(unsigned mode:{5u,9u})for(unsigned b:{1u,2u,4u,8u,16u})
 for(auto shape:{std::pair{4u,1u},std::pair{16u,17u},std::pair{132u,67u},
                std::pair{516u,259u}}){
  auto[w,h]=shape;unsigned block=mode==5?4096:65536;
  unsigned n=std::countr_zero(block/b),bw=1u<<((n+1)/2),bh=1u<<(n/2);
  unsigned depth=w==132?3:1;
  size_t ts=size_t((w+bw-1)/bw)*((h+bh-1)/bh)*block;
  size_t ls=size_t(w)*h*b;
  std::vector<uint8_t>source(ts*depth),expected(ls*depth),actual(ls*depth);
  for(size_t i=0;i<source.size();++i)source[i]=uint8_t(i*31^(i>>7)^(i>>17));
  Gen5FreshDetileShape s{mode,w,h,b,depth,source.size(),actual.size(),{},true};
  Gen5FreshDetilePlan p;
  assert(MakeGen5PatternDetilePlan(mode,w,h,b,source.size(),actual.size(),p.gpu,depth,&GetGen5SwizzlePattern));
  if(actual.size()>=4096)assert(MakeGen5FreshDetilePlan(s,p,&GetGen5SwizzlePattern));
  else assert(!MakeGen5FreshDetilePlan(s,p,&GetGen5SwizzlePattern));
  // Fresh admission has an existing4KiB minimum; test the generic plan below
  // that boundary independently, without weakening the runtime threshold.
  assert(MakeGen5PatternDetilePlan(mode,w,h,b,source.size(),actual.size(),p.gpu,depth,&GetGen5SwizzlePattern));
  for(unsigned z=0;z<depth;++z)
   assert(TransformGen5GuestImage(true,std::span<const uint8_t>(source).subspan(z*ts,ts),
    std::span<uint8_t>(expected).subspan(z*ls,ls),mode,w,h,b,true,z,false,false,false));
  for(unsigned i=0;i<actual.size();++i){auto address=Gen5DetileSourceByte(p.gpu,i);
   assert(address<source.size());actual[i]=source[address];
   if(b>=4&&i%4==0)assert(address%4==0);
  }
  assert(actual==expected);
  assert(MakeGen5GpuDetileDispatch(p.gpu,{65535,65535,65535},true));
  s.parent_bytes--;assert(!MakeGen5FreshDetilePlan(s,p,&GetGen5SwizzlePattern));
 }
}
''')

    def test_mip_crops_are_exact_and_new_policy_never_aliases_old(self):
        self.execute(self.prefix() + r'''
int main(){unsigned cases{},crops{};
 for(unsigned mode:{5u,9u})for(unsigned b:{1u,2u,4u,8u,16u})
 for(unsigned w:{16u,32u,64u,128u,516u})for(unsigned h:{16u,48u,129u}){
  AgcSampledMipZero mip;
  if(!PlanAgcSampledMipZero(w,h,b,8,mode,mip))continue;
  Gen5FreshDetileShape s{mode,w,h,b,1,size_t(mip.total_bytes),size_t(w)*h*b,mip,true};
  Gen5FreshDetilePlan p;Gen5FreshDetilePlans cache;
  if(!cache.Resolve(s,p,&GetGen5SwizzlePattern))continue;
  auto saved=p.gpu.tables;assert(cache.Resolve(s,p,&GetGen5SwizzlePattern));
  assert(p.gpu.tables==saved&&cache.hits==1);
  assert(!cache.Resolve(s,p)); // A previous cache hit cannot bypass a missing reader.
  std::vector<uint8_t>parent(s.parent_bytes),expected(s.linear_bytes);
  for(size_t i=0;i<parent.size();++i)parent[i]=uint8_t(i*17+i/257);
  assert(UploadAgcSampledMipZero(mip,parent,expected,mode,w,h,b));
  for(unsigned i=0;i<expected.size();++i){auto a=Gen5DetileSourceByte(p.gpu,i);
   assert(a<p.bytes&&p.offset+a<parent.size()&&expected[i]==parent[p.offset+a]);}
  ++cases;crops+=mip.x||mip.y;
  s.pattern_tiled=false;assert(!cache.Resolve(s,p,&GetGen5SwizzlePattern));
 }
 assert(cases>40&&crops>5);
}
''')

    def test_malformed_patterns_and_bounds_refuse_without_gpu_addressing(self):
        self.execute(self.prefix() + r'''
unsigned fault;
bool Pattern(unsigned m,unsigned b,std::array<uint32_t,16>&x,
 std::array<uint32_t,16>&y,uint32_t&bits,uint32_t&block,bool native){
 if(!GetGen5SwizzlePattern(m,b,x,y,bits,block,native))return false;
 switch(fault){case 1:block=8192;break;case 2:bits=31;break;case 3:x[0]=1;break;
 case 4:x[15]=1;break;case 5:x[2]=x[3];break;case 6:y[2]=1;break;
 case 7:x[2]=3;break;case 8:x[2]=4096;break;case 9:return false;}
 return true;
}
int main(){Gen5GpuDetilePlan p;
 for(fault=0;fault<10;++fault){bool ok=MakeGen5PatternDetilePlan(5,32,32,4,4096,4096,p,1,&Pattern);
  assert(ok==(fault==0));if(!ok)assert(p.tables.empty());}
 auto check=[&](unsigned m,unsigned w,unsigned h,unsigned b,size_t src,size_t dst,unsigned depth){
  assert(!MakeGen5PatternDetilePlan(m,w,h,b,src,dst,p,depth,&GetGen5SwizzlePattern));};
 check(24,32,32,4,65536,4096,1);check(0,32,32,4,4096,4096,1);
 check(5,32,32,3,4096,4096,1);check(5,0,32,4,4096,4096,1);
 check(5,32768,32,4,4096,4096,1);check(5,32,32,4,4095,4096,1);
 check(5,32,32,4,4096,4095,1);check(5,32,32,4,4096,4096,0);
 check(5,32,32,4,4096,4096,257);check(9,32,32,4,4096,4096,1);
 assert(!MakeGen5PatternDetilePlan(5,32,32,4,4096,4096,p,1,nullptr));
}
''')

    def test_default_off_scope_and_no_ps4_tokens(self):
        from tests.test_ps5_gpu_content_ps4_isolation_execution import GpuContentPs4Isolation
        self.assertEqual(GpuContentPs4Isolation().preprocess(
            (NATIVE / 'gen5_gpu_pattern_detile.h').read_text()), [])
        text = (NATIVE / 'vulkan_presenter.cpp').read_text()
        self.assertIn('presenter.fresh_pattern_upload_flow = presenter.fresh_cpu_upload_flow &&', text)
        self.assertIn('Ps5TitleScopedDiagnosticEnabled("diag-ps5-fresh-pattern-input-scoped")', text)
        self.assertIn('fresh, &GetGen5SwizzlePattern)', text)
        self.assertIn('if (!read_source_window(submitted_memory_context, guest.guest_address, native.guest_size,', text)
        self.assertIn('if (prepare_fresh_gpu_source(guest, native)) continue;', text)

    def test_presenter_ps4_tokens_equal_exact_immediate_r65_source(self):
        from tests.test_ps5_gpu_content_ps4_isolation_execution import GpuContentPs4Isolation
        source = (NATIVE / 'vulkan_presenter.cpp').read_bytes()
        from tests.test_ps5_retired_image_memory_execution import before_r72_presenter
        old = before_r72_presenter(source)
        changes = [
            ('    bool fresh_pattern_upload_flow{};\n', ''),
            ('        presenter.fresh_pattern_upload_flow = presenter.fresh_cpu_upload_flow &&\n'
             '            Ps5TitleScopedDiagnosticEnabled("diag-ps5-fresh-pattern-input-scoped");\n', ''),
            ('                native.linear_size, native.sampled_mip_zero,\n'
             '                presenter.fresh_pattern_upload_flow && (guest.tile_mode == 5u || guest.tile_mode == 9u)},\n'
             '                fresh, &GetGen5SwizzlePattern)) return false;',
             '                native.linear_size, native.sampled_mip_zero}, fresh)) return false;'),
            ('            const bool pattern_candidate = presenter.fresh_pattern_upload_flow &&\n'
             '                (guest.tile_mode == 5u || guest.tile_mode == 9u);\n', ''),
            ('                (guest.tile_mode == 24u || guest.tile_mode == 27u || pattern_candidate) &&\n'
             '                (AgcNativeSwizzleEquation(guest.tile_mode, native.element_bytes) || pattern_candidate) &&',
             '                (guest.tile_mode == 24u || guest.tile_mode == 27u) &&\n'
             '                AgcNativeSwizzleEquation(guest.tile_mode, native.element_bytes) &&'),
        ]
        for new, previous in changes:
            new, previous = new.encode(), previous.encode()
            self.assertEqual(old.count(new), 1)
            old = old.replace(new, previous)
        record = Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-sons-r65-20261028/source-inputs-after.json')
        expected = json.loads(record.read_text())['src/executor/ps5_desktop/vulkan_presenter.cpp']
        self.assertEqual(hashlib.sha256(old).hexdigest(), expected)
        preprocessor = GpuContentPs4Isolation()
        self.assertEqual(preprocessor.preprocess(old.decode()), preprocessor.preprocess(source.decode()))


if __name__ == '__main__':
    unittest.main()
