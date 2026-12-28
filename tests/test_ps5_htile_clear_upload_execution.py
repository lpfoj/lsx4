"""Execute the production HTILE dead-detile gate, converter and exact scope."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp'
HEADER = (ROOT / 'src/executor/ps5_desktop/gen5_htile_clear_upload.h').as_posix()
PREAMBLE = '#include "' + HEADER + '"\n' + r'''
#include <cassert>
#include <vector>
using namespace Lsx4::Ps5Desktop;
inline int __builtin_ctz(unsigned v){return std::countr_zero(v);}
inline int __builtin_popcount(unsigned v){return std::popcount(v);}
'''


class HtileClearUpload(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_actual_swizzle_clear_alias_padding_and_final_publication_match(self):
        source = SOURCE.read_text()
        functions = '\n'.join(execution.block(source, name) for name in (
            'bool GetGen5SwizzlePattern(', 'std::size_t Gen5GuestImageStorageBytes(',
            'bool TransformGen5GuestImage('))
        self.execute(PREAMBLE + functions + r'''
int main() {
 unsigned cases=0;
 for(unsigned bytes:{1u,2u,4u})
 for(auto shape:{std::pair{1u,1u},std::pair{127u,65u},
                  std::pair{640u,360u},std::pair{1920u,1080u}})
 for(uint32_t value:{0u,0x3f80a579u}) {
  const auto [w,h]=shape;
  const auto guest_size=Gen5GuestImageStorageBytes(w,h,24u,bytes);
  const auto linear_size=size_t(w)*h*bytes;
  std::vector<uint8_t> fresh(guest_size);
  for(size_t i=0;i<fresh.size();++i)fresh[i]=uint8_t((i*19)^(i>>7)^cases);
  auto control=fresh,candidate=fresh;
  std::vector<uint8_t> original(linear_size,0x91),direct(linear_size,0x72);
  unsigned original_detiles=0,direct_detiles=0,original_retiles=0,direct_retiles=0;
  auto prepare=[&](bool enabled,auto& tiled,auto& linear,unsigned& detiles,unsigned& retiles) {
   bool used=false;
   const auto result=PrepareGen5HtileDepthUpload(enabled,true,24u,w,h,bytes,value,true,
    tiled,linear,[&]{++detiles;return TransformGen5GuestImage(true,tiled,linear,24u,w,h,bytes,true);},
    [&]{++retiles;return TransformGen5GuestImage(false,linear,tiled,24u,w,h,bytes,true);},&used);
   assert(result==Gen5HtileDepthUploadResult::Success && used==enabled);
  };
  prepare(false,control,original,original_detiles,original_retiles);
  prepare(true,candidate,direct,direct_detiles,direct_retiles);
  assert(original_detiles==1 && direct_detiles==0 && original_retiles==1 && direct_retiles==1);
  assert(original==direct && control==candidate);
  // A real sampled alias must receive exactly the same pre-draw clear.
  std::vector<uint8_t> sampled(linear_size);
  assert(TransformGen5GuestImage(true,candidate,sampled,24u,w,h,bytes,true));
  assert(sampled==original);
  // Identify active tiled bytes with the actual converter. All other bytes
  // are padding and must retain the fresh input, including partial macro tiles.
  std::vector<uint8_t> active(guest_size),ones(linear_size,0xff);
  assert(TransformGen5GuestImage(false,ones,active,24u,w,h,bytes,true));
  for(size_t i=0;i<guest_size;++i)if(!active[i])assert(candidate[i]==fresh[i]);
  // Model GPU writes and execute the real final retile: whole publication,
  // not just visible texels, remains byte-for-byte identical.
  for(size_t i=0;i<linear_size;i+=17)original[i]^=0x58;
  direct=original;
  assert(TransformGen5GuestImage(false,original,control,24u,w,h,bytes,true));
  assert(TransformGen5GuestImage(false,direct,candidate,24u,w,h,bytes,true));
  assert(control==candidate);
  for(size_t i=0;i<guest_size;++i)if(!active[i])assert(candidate[i]==fresh[i]);
  ++cases;
 }
 assert(cases==24);
}
''')

    def test_disabled_nonclear_unknown_invalid_and_failure_routes(self):
        self.execute(PREAMBLE + r'''
int main() {
 std::vector<uint8_t> tiled(65536,0xa1),linear(16,0x91);
 unsigned detiles=0,retiles=0;
 bool used=true,detile_ok=true,retile_ok=true;
 auto run=[&](bool enabled,bool clear,unsigned mode,unsigned bytes,bool native,size_t input,size_t output) {
  return PrepareGen5HtileDepthUpload(enabled,clear,mode,2u,2u,bytes,0x3f800000u,native,
   std::span(tiled).first(input),std::span(linear).first(output),
   [&]{++detiles;return detile_ok;},[&]{++retiles;return retile_ok;},&used);
 };
 assert(run(false,true,24,4,true,65536,16)==Gen5HtileDepthUploadResult::Success);
 assert(!used&&detiles==1&&retiles==1);
 assert(run(true,false,24,4,true,65536,16)==Gen5HtileDepthUploadResult::Success);
 assert(!used&&detiles==2&&retiles==1);
 for(auto mode:{0u,5u,9u,27u,999u}) {
  assert(run(true,true,mode,4,true,65536,16)==Gen5HtileDepthUploadResult::Success);
  assert(!used);
 }
 assert(run(true,true,24,4,false,65536,16)==Gen5HtileDepthUploadResult::Success&&!used);
 assert(run(true,true,24,4,true,65535,16)==Gen5HtileDepthUploadResult::Success&&!used);
 assert(run(true,true,24,4,true,65536,12)==Gen5HtileDepthUploadResult::Success&&!used);
 for(unsigned bytes:{0u,3u,8u,16u})assert(!Gen5HtileClearCanSkipDetile(24,2,2,bytes,true,65536,16));
 for(auto shape:{std::pair{0u,2u},std::pair{2u,0u},std::pair{8193u,2u},std::pair{2u,8193u}})
  assert(!Gen5HtileClearCanSkipDetile(24,shape.first,shape.second,4,true,65536,16));
 // Invalid layout keeps the original failure location, without clear mutation.
 detile_ok=false;const auto before=linear;const auto before_retiles=retiles;
 assert(run(true,true,24,4,true,65535,16)==Gen5HtileDepthUploadResult::UploadLayout);
 assert(!used&&linear==before&&retiles==before_retiles);
 // A failed pre-draw retile is still a clear-layout failure, never success.
 detile_ok=true;retile_ok=false;
 assert(run(true,true,24,4,true,65536,16)==Gen5HtileDepthUploadResult::ClearLayout&&!used);
 // Invalid fill retains the original rejection after its original detile.
 assert(run(true,true,24,3,true,65536,15)==Gen5HtileDepthUploadResult::ClearLayout&&!used);
}
''')

    def test_real_exact_title_gate_and_renderer_order(self):
        runtime = (ROOT / 'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        parser = execution.block(runtime, 'bool Ps5MarkerAppliesToTitle(').replace(
            'std::fopen(path, "rb")', 'OpenMarker(path)')
        gate = execution.block(runtime, 'bool Ps5TitleScopedDiagnosticEnabled(')
        self.execute(r'''
#include <atomic>
#include <cassert>
#include <cstdio>
#include <cstring>
#include <string>
#include <string_view>
std::atomic<bool> g_ps5_marker_title_ready{false};
std::string g_ps5_marker_title="PPSA28997_00",content="PPSA28997";
bool exists=true;
unsigned opens=0;
FILE* OpenMarker(const char* path) {
 ++opens;
 assert(std::string(path)=="/data/user/0/app.lsx4.android/files/lsx4-home/diag-ps5-htile-clear-direct-scoped");
 if(!exists)return nullptr;
 auto* file=std::tmpfile();assert(file);
 assert(std::fwrite(content.data(),1,content.size(),file)==content.size());std::rewind(file);return file;
}
''' + parser + '\n' + gate + r'''
int main() {
 const auto* name="diag-ps5-htile-clear-direct-scoped";
 assert(!Ps5TitleScopedDiagnosticEnabled(name)&&opens==0);
 g_ps5_marker_title_ready=true;
 assert(Ps5TitleScopedDiagnosticEnabled(name));
 for(const char* title:{"PPSA02929","PPSA03061","PPSA21564","CUSA03173",""}) {
  g_ps5_marker_title=title;assert(!Ps5TitleScopedDiagnosticEnabled(name));
 }
 g_ps5_marker_title="PPSA28997_00";
 for(const char* marker:{""," \t\n,;","PPSA289970","PPSA02929"}) {
  content=marker;assert(!Ps5TitleScopedDiagnosticEnabled(name));
 }
 content="PPSA28997";exists=false;assert(!Ps5TitleScopedDiagnosticEnabled(name));
}
''')
        source = SOURCE.read_text()
        refresh = execution.block(source, 'void RefreshGen5ResidentDiagnostics(Presenter& presenter) {')
        self.assertIn('std::chrono::seconds(2)', refresh)
        self.assertIn('presenter.htile_clear_direct_diagnostic=\n'
                      '        Ps5TitleScopedDiagnosticEnabled("diag-ps5-htile-clear-direct-scoped")', refresh)
        self.assertIn('bool htile_clear_direct_diagnostic{};', source)
        graphics = execution.block(source, 'bool ExecuteVulkanGen5Graphics(')
        prepare = graphics.index('const auto upload_result=PrepareGen5HtileDepthUpload(')
        self.assertLess(graphics.index('snapshot.Read(attachment_pool,bytes'), prepare)
        self.assertLess(graphics.index('DecodeAgcHtileUniform('), prepare)
        self.assertIn('tiled=depth_guest_snapshots[plane];depth_alias=true;', graphics)
        self.assertIn('return TransformGen5GuestImage(false,linear,depth_guest_snapshots[plane]', graphics)
        self.assertLess(graphics.index('result = SubmitCommandBuffersAndRetire('),
                        graphics.index('write_bytes(memory_context,depth_addresses[plane]'))


if __name__ == '__main__':
    unittest.main()
