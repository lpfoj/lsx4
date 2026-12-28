"""Color readback GPU dwords vs the real CPU, preserving fresh dirty padding."""
from pathlib import Path
import re
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class ColorGpuRetile(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_direct_staging_shader_equations_match_full_cpu_bytes(self):
        source = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        functions = '\n'.join(execution.block(source, name) for name in
            ('bool GetGen5SwizzlePattern(', 'bool TransformGen5GuestImage('))
        self.execute('#include "'+(ROOT/'src/executor/ps5_desktop/agc_video_scanout.h').as_posix()+'"\n'
            '#include "'+(ROOT/'src/executor/ps5_desktop/gen5_color_retile_plan.h').as_posix()+'"\n'
            '#include "'+(ROOT/'src/executor/ps5_desktop/gen5_color_padding_seed.h').as_posix()+'"\n'+r'''
#include <cassert>
#include <cstring>
#include <vector>
inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}
inline int __builtin_popcount(unsigned v){return std::popcount(v);}
using namespace Lsx4::Ps5Desktop;
''' + functions + r'''
int main() {
 for(unsigned mode:{24u,27u})for(unsigned b:{4u,8u,16u})
 for(auto shape:{std::pair{1u,1u},std::pair{17u,9u},std::pair{516u,259u},
                 std::pair{1920u,1080u},std::pair{3840u,2160u},std::pair{4100u,33u}}) {
  auto [w,h]=shape;const unsigned bits=16u-std::countr_zero(b);
  const unsigned bw=1u<<((bits+1)/2),bh=1u<<(bits/2);
  const size_t ts=size_t((w+bw-1)/bw)*((h+bh-1)/bh)*65536u+65536u;
  const size_t ls=size_t(w)*h*b,offset=260,original=offset+ls+1028;
  Gen5ColorRetilePlan p;
  assert(MakeGen5ColorRetilePlan(mode,w,h,b,ts,ls,offset,original,256,0x20000000u,p));
  assert(p.descriptor_offset==256&&p.source_word==1&&p.table_offset==original);
  assert(p.descriptor_bytes==p.staging_end-256&&p.table_word==(original-256)/4);
  std::vector<uint32_t> staging((p.staging_end+16)/4,0x15151515);
  auto* raw=reinterpret_cast<uint8_t*>(staging.data());
  unsigned seed=0x239;for(size_t i=0;i<ls;++i){seed=seed*1664525+1013904223;raw[offset+i]=seed>>24;}
  std::memcpy(raw+p.table_offset,p.swizzle.tables.data(),p.swizzle.tables.size()*4);
  std::vector<uint8_t> ref(ts+17),actual;
  for(auto& v:ref){seed=seed*1664525+1013904223;v=seed>>24;}
  actual=ref;
  std::fill(actual.begin()+5,actual.begin()+5+ts,0xa9); // previous allocation poison
  size_t copied=SIZE_MAX;
  assert(SeedGen5ColorRetilePadding(std::span<uint8_t>(actual).subspan(5,ts),
      std::span<const uint8_t>(ref).subspan(5,ts),mode,w,h,b,copied));
  assert(copied<=ts&&copied>=65536); // fresh tail, not old allocation authority
  auto oracle=std::span<uint8_t>(ref).subspan(5,ts);
  assert(TransformGen5GuestImage(false,{raw+offset,ls},oracle,mode,w,h,b,true,0,false,false,false));
  const auto* words=staging.data()+p.descriptor_offset/4;
  std::vector<bool> written(ts/4);
  // Execute the GLSL address expression, not Gen5DetileSourceByte().
  for(unsigned word=0;word<p.swizzle.word_count;++word) {
   const unsigned byte=word*4,z=byte/p.swizzle.linear_slice_bytes,local=byte%p.swizzle.linear_slice_bytes;
   const unsigned pixel=local/b,x=pixel%w,y=pixel/w;
   const unsigned address=z*p.swizzle.source_slice_bytes+
       (words[p.table_word+x]^words[p.table_word+w+y]^words[p.table_word+w+2*h+z])+
       words[p.table_word+w+h+y]+local%b;
   assert(address%4==0&&address+4<=ts&&!written[address/4]);written[address/4]=true;
   std::memcpy(actual.data()+5+address,&words[p.source_word+word],4);
  }
  assert(actual==ref); // all active bytes, dirty padded blocks, 5/12-byte canaries
  if(w==3840&&h==2160)assert(copied<ts/8); // bulk active-block seed actually elided
 }
 Gen5ColorRetilePlan p;
 assert(MakeGen5ColorRetilePlan(27,17,9,4,65536,612,260,2048,256,65536,p));
 const auto range=p.descriptor_bytes;
 assert(!MakeGen5ColorRetilePlan(27,17,9,4,65536,612,260,2048,256,65535,p));
 assert(!MakeGen5ColorRetilePlan(27,17,9,4,65536,612,260,2048,0,65536,p));
 assert(!MakeGen5ColorRetilePlan(27,17,9,4,65536,612,260,2048,3,65536,p));
 assert(!MakeGen5ColorRetilePlan(27,17,9,4,65536,612,261,2048,256,65536,p));
 assert(!MakeGen5ColorRetilePlan(27,17,9,4,65536,612,260,2049,256,65536,p));
 assert(!MakeGen5ColorRetilePlan(27,17,9,4,65536,612,260,868,256,65536,p));
 assert(!MakeGen5ColorRetilePlan(27,17,9,4,65536,612,260,SIZE_MAX-3,256,SIZE_MAX,p));
 assert(!MakeGen5ColorRetilePlan(27,17,9,4,65536,612,260,0x20000000u,256,SIZE_MAX,p));
 for(unsigned b:{1u,2u,3u,32u})
  assert(!MakeGen5ColorRetilePlan(27,17,9,b,65536,17*9*b,256,65536,256,0x20000000u,p));
 assert(range>612);
 std::vector<uint8_t> dst(65536,0xa9),fresh(65536,0xc7);const auto before=dst;size_t copied{};
 for(unsigned mode:{0u,9u,23u,28u})
  assert(!SeedGen5ColorRetilePadding(dst,fresh,mode,128,128,4,copied)&&dst==before);
 assert(!SeedGen5ColorRetilePadding(dst,std::span<const uint8_t>(fresh).first(65535),27,128,128,4,copied)&&dst==before);
 assert(!SeedGen5ColorRetilePadding(dst,fresh,27,129,129,4,copied)&&dst==before);
 assert(!SeedGen5ColorRetilePadding(dst,fresh,27,128,128,3,copied)&&dst==before);
 assert(SeedGen5ColorRetilePadding(dst,fresh,27,128,128,4,copied)&&copied==0&&dst==before);
}
''')

    def test_retirement_fallback_and_complete_publication_contract(self):
        source = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        body = execution.block(source, 'bool ExecuteVulkanGen5Graphics(')
        self.assertNotIn('ColorRetileJob', execution.block(source, 'bool ExecuteVulkanGen5ComputeImages('))
        for text in ('native_colors && color_mode==AgcColorMode::Normal',
                     'presenter.queue_supports_compute', '!presenter.color_retile_failed',
                     'maxComputeWorkGroupInvocations>=128u', 'maxStorageBufferRange',
                     'maxPushConstantsSize>=32u', 'minStorageBufferOffsetAlignment',
                     'image.guest_size>128u*1024u*1024u-output_bytes',
                     'color_snapshots[job.slot].data()', 'job.plan.descriptor_offset',
                     'job.plan.descriptor_bytes', 'color_retile_jobs.clear();',
                     'VK_ACCESS_TRANSFER_WRITE_BIT|VK_ACCESS_HOST_WRITE_BIT',
                     'gpu_detile_jobs.empty() && color_retile_jobs.empty()',
                     'presenter.color_retile_verified>=16u',
                     'std::memcmp(snapshot.data(),found->tiled.map,snapshot.size())==0',
                     'presenter.color_retile_failed=true;',
                     'publication, tiled.size()', 'publication,snapshot.size()',
                     'target.retained_source.get(),publication,tiled.size()'):
            self.assertIn(text, body)
        self.assertLess(body.index('snapshot.Read('), body.index('create_buffer(job.tiled'))
        self.assertLess(body.index('job.plan.table_offset,\n'), body.index('staging, staging_size,'))
        copy = body.index('staging.buffer, 1, &target_copy)')
        dispatch = body.index('presenter.color_retile_pipeline.pipeline', copy)
        retire = body.index('result = SubmitCommandBuffersAndRetire(', dispatch)
        publication = body.index('const auto retile_color=', retire)
        self.assertLess(copy, dispatch)
        self.assertLess(dispatch, retire)
        self.assertLess(retire, publication)
        self.assertIn('if (result != VK_SUCCESS)', body[retire:publication])


        witness=body.index('pool_resources_retired=!deferred_submission;',retire)
        owned=body.index('SubmitGen5DeferredDraw(presenter, std::move(owned))')
        sync_drain=body.index('result = DrainGen5DeferredDraws(presenter);',owned)
        self.assertLess(owned,sync_drain)
        self.assertLess(sync_drain,retire)
        self.assertIn('if (result != VK_SUCCESS) return fail("gen5 deferred draw ordered boundary", result);',body[sync_drain:retire])
        self.assertIn('if (result != VK_SUCCESS)',body[retire:witness])
        self.assertIn('return fail("gen5 graphics submit/retire", result);',body[retire:witness])
        self.assertLess(witness,publication)
        self.assertNotIn('vkCmdCopyBuffer', body[copy:retire])
        self.assertIn('(!found->padding_seeded || presenter.color_padding_verified>=16u)',body)
        self.assertIn('&job.plan.swizzle,&job.padding_seeded',body)
        self.assertIn('SeedGen5ColorRetilePadding(',body)
        teardown = execution.block(source, 'void DestroyPresenter(')
        self.assertLess(teardown.index('WaitForPresenterDeviceRetirement('),
                        teardown.index('color_retile_pipeline.Destroy('))

    def test_actual_publication_selection_verifies_then_disables_on_mismatch(self):
        source = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        functions = '\n'.join(execution.block(source, name) for name in
            ('bool GetGen5SwizzlePattern(', 'bool TransformGen5GuestImage('))
        selector = execution.block(source, 'const auto retile_color=').replace(
            'TransformGen5GuestImage(', 'CountedTransform(') + ';'
        self.execute('#include "'+(ROOT/'src/executor/ps5_desktop/agc_video_scanout.h').as_posix()+'"\n'+r'''
#include <algorithm>
#include <cassert>
#include <cstring>
#include <string>
#include <vector>
inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}
inline int __builtin_popcount(unsigned v){return std::popcount(v);}
using namespace Lsx4::Ps5Desktop;
constexpr int ANDROID_LOG_INFO=1,ANDROID_LOG_ERROR=2;
template<class... T>void __android_log_print(T...){}
struct Probe {void Append(const std::string&,bool){}};
''' + functions + r'''
unsigned cpu_calls{};
bool CountedTransform(bool to,std::span<const uint8_t> src,std::span<uint8_t> dst,
        unsigned tile,unsigned width,unsigned height,unsigned bytes,bool native,unsigned slice,bool materialize,
        bool zero=true,bool local=true,bool padding=false,bool wide=false){
 ++cpu_calls;return TransformGen5GuestImage(to,src,dst,tile,width,height,bytes,native,slice,materialize,
     zero,local,padding,wide);
}
int main() {
 const unsigned render_width=17,render_height=9,b=4,tile=27;
 const size_t linear_bytes=render_width*render_height*b,guest_bytes=65536;
 std::vector<uint8_t> input(linear_bytes+16,0x55),fresh(guest_bytes,0xc7),reference=fresh,gpu=fresh;
 assert(TransformGen5GuestImage(false,{input.data()+8,linear_bytes},reference,
     tile,render_width,render_height,b,true,0,false,false,false));gpu=reference;
 struct Image {size_t staging_offset{},linear_size{};unsigned element_bytes{};};
 std::vector<Image> color_images{{8,linear_bytes,b}};
 struct Buffer {void* map{};bool cached_readback{true};};
 Buffer staging{input.data()};
 struct Job {unsigned slot{};Buffer tiled;bool padding_seeded{};};std::vector<Job> color_retile_jobs{{0,{gpu.data()}}};
 struct Presenter {bool color_retile_failed{};unsigned color_retile_verified{};
     uint64_t color_retile_outputs{},color_retile_bytes{};Probe* allocation_probe{};
     unsigned color_padding_verified{};bool wide_swizzle_diagnostic{};}presenter;
 struct {bool native_raster_domain{true};}draw;
''' + selector + r'''
 for(unsigned n=0;n<16;++n) {
  auto snapshot=fresh;const auto* selected=retile_color(0,snapshot,tile);
  assert(selected==gpu.data()&&snapshot==reference&&!presenter.color_retile_failed);
  assert(presenter.color_retile_verified==n+1&&cpu_calls==n+1);
 }
 auto snapshot=fresh;
 assert(retile_color(0,snapshot,tile)==gpu.data()&&cpu_calls==16&&snapshot==fresh);
 assert(presenter.color_retile_outputs==1&&presenter.color_retile_bytes==guest_bytes);
 // Enabling padding-only after full-seed verification requires its OWN oracle.
 color_retile_jobs[0].padding_seeded=true;
 for(unsigned n=0;n<16;++n) {
  snapshot=fresh;assert(retile_color(0,snapshot,tile)==gpu.data()&&snapshot==reference);
  assert(presenter.color_padding_verified==n+1&&cpu_calls==17+n);
 }
 snapshot=fresh;assert(retile_color(0,snapshot,tile)==gpu.data()&&snapshot==fresh&&cpu_calls==32);
 // Mandatory CPU route when helper admission/allocation failed.
 color_retile_jobs.clear();snapshot=fresh;
 assert(retile_color(0,snapshot,tile)==snapshot.data()&&snapshot==reference&&cpu_calls==33);
 color_retile_jobs.push_back({0,{gpu.data()}});
 presenter.color_retile_verified=0;gpu.back()^=1;snapshot=fresh;
 assert(retile_color(0,snapshot,tile)==snapshot.data()&&snapshot==reference);
 assert(presenter.color_retile_failed&&presenter.color_retile_verified==0&&cpu_calls==34);
 // Even a restored GPU result cannot re-enable a failed session implicitly.
 gpu=reference;color_retile_jobs[0].tiled.map=gpu.data();snapshot=fresh;
 assert(retile_color(0,snapshot,tile)==snapshot.data()&&snapshot==reference&&cpu_calls==35);
}
''')

    def test_compiled_shader_has_baseline_version_and_separate_push_abi(self):
        folder = ROOT/'src/executor/ps5_desktop'
        header = (folder/'gen5_color_retile_spirv.h').read_text()
        code = [int(word, 16) for word in re.findall(r'0x([0-9a-fA-F]{8})', header)]
        self.assertEqual(code[:2], [0x07230203, 0x00010000])
        offsets, bindings, local_size = [], [], []
        i = 5
        while i < len(code):
            size, op = code[i] >> 16, code[i] & 65535
            self.assertGreater(size, 0)
            args = code[i+1:i+size]
            if op == 72 and args[2] == 35:
                offsets.append(args[3])
            if op == 71 and args[1] == 33:
                bindings.append(args[2])
            if op == 16 and args[1] == 17:
                local_size.append(args[2:])
            i += size
        self.assertEqual(i, len(code))
        self.assertEqual(sorted(set(bindings)), [0, 1])
        self.assertTrue(set(range(0, 32, 4)).issubset(offsets))
        self.assertEqual(local_size, [[128, 1, 1]])
        self.assertIn('VK_SHADER_STAGE_COMPUTE_BIT,0,32', (folder/'gen5_color_retile_pipeline.h').read_text())
        self.assertIn('VK_SHADER_STAGE_COMPUTE_BIT,0,28', (folder/'gen5_gpu_retile_pipeline.h').read_text())


if __name__ == '__main__':
    unittest.main()
