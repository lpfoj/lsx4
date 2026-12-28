"""Real display policy and retired descriptor capacity reuse, never fake FPS."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src/executor/ps5_desktop'

class HandheldResourceBundle(unittest.TestCase):
    execute = support.ExactSnapshotRetry.execute

    def test_display_policy_uses_identified_session_and_rejects_conflicting_titles(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+
            (SRC/'gen5_android_display_policy.h').as_posix()+'"\n'+r'''
#include <cassert>
int main(){
 using Lsx4::Ps5Desktop::Gen5AndroidSessionDisplayClass;
 for(int value=-2;value<7;++value){
  for(auto configured:{"","LOCAL","PPSA28997"}){
   assert(Gen5AndroidSessionDisplayClass(value,configured,"PPSA28997",false)==value);
   assert(Gen5AndroidSessionDisplayClass(value,configured,"PPSA28997",true)==(value==2?1:value));
   for(auto active:{"","LOCAL","PPSA2899","PPSA289970","PPSA21564","CUSA00004"})
    assert(Gen5AndroidSessionDisplayClass(value,configured,active,true)==value);
  }
  for(auto configured:{"PPSA21564","CUSA00004","local","unknown","PPSA289970"})
   assert(Gen5AndroidSessionDisplayClass(value,configured,"PPSA28997",true)==value);
 }
}
''')
        runtime=(SRC/'runtime_api.cpp').read_text()
        call=support.block(runtime,'if (symbol == "utPrVdxio-8")')
        self.assertIn('Gen5AndroidSessionDisplayClass(',call)
        self.assertIn('g_runtime.active_artifact_title, handheld_display_selected',call)
        self.assertIn('g_runtime.configured_artifact_title,',call)
        self.assertIn('TryWriteGuestBytes(',call)

    def test_display_class_is_title_scoped_off_by_default_and_not_render_scaling(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+
            (SRC/'gen5_android_display_policy.h').as_posix()+'"\n'+r'''
#include <cassert>
int main(){
 using Lsx4::Ps5Desktop::Gen5AndroidDisplayClass;
 for(int value=-2;value<7;++value){
  assert(Gen5AndroidDisplayClass(value,"PPSA28997",false)==value);
  for(auto title:{"","PPSA2899","PPSA289970","PPSA21564","CUSA00004"})
   assert(Gen5AndroidDisplayClass(value,title,true)==value);
  assert(Gen5AndroidDisplayClass(value,"PPSA28997",true)==(value==2?1:value));
 }
}
''')
        runtime=(SRC/'runtime_api.cpp').read_text()
        self.assertIn('diag-ps5-handheld-display-scoped',runtime)
        self.assertIn('render-scale-unchanged=1',runtime)
        presenter=(SRC/'vulkan_presenter.cpp').read_text()
        self.assertIn('g_pipeline_cache_title == "PPSA28997" &&\n        Ps5TitleScopedDiagnosticEnabled("diag-ps5-compatible-descriptor-pools-scoped")',presenter)
        self.assertIn('shape = resource.shape;',presenter)

    def test_compatible_pool_never_weakens_device_capacity_reset_or_retirement(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "'+
            (SRC/'gen5_retired_descriptor_cache.h').as_posix()+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
using Cache=Gen5RetiredDescriptorCache<unsigned,unsigned>;
int main(){
 Cache cache;Cache::Shape capacity{2,{8,4,6,16}},small{1,{3,2,1,5}};
 unsigned resets{},deaths{};
 auto destroy=[&](auto&r){++deaths;r={};};
 auto reset=[&](auto&r){++resets;assert(r.shape==capacity);return true;};
 const Gen5CommandRetirementProof good{true,true,true,false,false};
 Cache::Resource resource{1,9,42,capacity},out;
 assert(cache.Return(true,1u,9,resource,good,destroy));
 assert(!cache.TakeCompatible(false,1u,9,false,small,out,reset,destroy));
 assert(!cache.TakeCompatible(true,1u,9,true,small,out,reset,destroy));
 assert(!cache.TakeCompatible(true,2u,9,false,small,out,reset,destroy));
 assert(!cache.TakeCompatible(true,1u,10,false,small,out,reset,destroy));
 for(unsigned index=0;index<5;++index){auto too_big=capacity;
  if(index==4)too_big.sets=3;else ++too_big.counts[index];
  assert(!cache.TakeCompatible(true,1u,9,false,too_big,out,reset,destroy));}
 assert(!resets&&cache.Count()==1);
 for(unsigned i=0;i<2048;++i){
  assert(cache.TakeCompatible(true,1u,9,false,small,out,reset,destroy));
  assert(out.pool==42&&out.shape==capacity&&cache.Count()==0);
  assert(cache.Return(true,1u,9,out,good,destroy));
 }
 assert(resets==2048&&!deaths);
 // A larger original request still fits after all the smaller uses: capacity
 // must not silently shrink to the requested shape in renderer cleanup.
 assert(cache.Take(true,1u,9,false,capacity,out,reset,destroy));
 for(unsigned bits=0;bits<31;++bits){
  Gen5CommandRetirementProof bad{bool(bits&1),bool(bits&2),bool(bits&4),!bool(bits&8),!bool(bits&16)};
  assert(!cache.Return(true,1u,9,out,bad,destroy)&&out.pool==42);
 }
 assert(cache.Return(true,1u,9,out,good,destroy));
 assert(!cache.TakeCompatible(true,1u,9,false,small,out,[](auto&){return false;},destroy));
 assert(!out.pool&&deaths==1&&cache.stats.reset_failures==1&&cache.Count()==0);
}
''')

    def test_ps4_tokens_equal_immediate_prechange_source(self):
        from tests.test_ps5_gpu_content_ps4_isolation_execution import GpuContentPs4Isolation
        preprocessor=GpuContentPs4Isolation()
        before=Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-sons-r33-20261028\before')
        if not before.is_dir():
            self.skipTest('Private immediate-before snapshot not present on this machine')
        for name in ('runtime_api.cpp','vulkan_presenter.cpp'):
            self.assertEqual(preprocessor.preprocess((before/name).read_text()),
                             preprocessor.preprocess((SRC/name).read_text()),name)
        self.assertFalse(preprocessor.preprocess((SRC/'gen5_android_display_policy.h').read_text()))

    def test_missing_asset_diagnostic_is_bounded_deduplicated_and_preserves_errno(self):
        body=support.block((SRC/'runtime_api.cpp').read_text(),
                           'void ReportPs5TestAssetOpenFailure(')
        self.execute(r'''
#include <cassert>
#include <cerrno>
#include <mutex>
#include <string>
#include <string_view>
#include <unordered_set>
constexpr int ANDROID_LOG_WARN=5;
bool selected=false;unsigned logs=0;
namespace Lsx4::Ps5Desktop {
bool Ps5TitleScopedDiagnosticEnabled(const char*) {errno=EACCES;return selected;}
}
int __android_log_print(int,const char*,const char*,...) {++logs;errno=EINVAL;return 0;}
''' + body + r'''
int main(){
 errno=ENOENT;ReportPs5TestAssetOpenFailure("/app0/Media/optional");
 assert(errno==ENOENT&&!logs);
 selected=true;errno=ENOSPC;
 ReportPs5TestAssetOpenFailure("/savedata0/private");assert(errno==ENOSPC&&!logs);
 for(unsigned n=0;n<100;++n){errno=ENOENT;
  auto name=std::string("/app0/Media/")+std::to_string(n);
  ReportPs5TestAssetOpenFailure(name);ReportPs5TestAssetOpenFailure(name);
  assert(errno==ENOENT&&logs==(n<64?n+1:64));
 }
 selected=false;errno=EBUSY;ReportPs5TestAssetOpenFailure("/app0/Media/another");
 assert(errno==EBUSY&&logs==64);
}
''')

if __name__=='__main__':unittest.main()
