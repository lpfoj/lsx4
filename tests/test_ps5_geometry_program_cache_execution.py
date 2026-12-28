"""Exercise the real immutable geometry-program memo, never a GPU-output shortcut."""
import ast
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
from tests import test_ps5_barycentric_geometry_execution as bridge

ROOT=Path(__file__).resolve().parents[1]
tree=ast.parse(Path(bridge.__file__).read_text())
literal=next(n.value for n in ast.walk(tree) if isinstance(n,ast.Constant) and isinstance(n.value,str)
             and 'Words vertex()' in n.value)
FIXTURE=literal[:literal.index('int main()')]

class GeometryProgramCache(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_exact_transform_reuse_mutation_collision_and_limits(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n'+
          '#include "'+(ROOT/'src/executor/ps5_desktop/gen5_barycentric_geometry.h').as_posix()+'"\n'+
          '#include <list>\n#include <new>\n#define private public\n'+
          '#include "'+(ROOT/'src/executor/ps5_desktop/gen5_geometry_program_cache.h').as_posix()+'"\n'+
          '#undef private\n'+FIXTURE+r'''
int main() {
 auto vs=vertex(),ps=pixel();const Gen5GeometryLimits limits{128,128,1024,256,112};
 Gen5GeometryProgramCache cache;Gen5GeometryBridge expected,actual;std::string error;
 assert(LowerGen5BarycentricsWithGeometry(vs,ps,4,limits,expected,error));
 assert(cache.Resolve(vs,ps,4,limits,actual,error));
 for(unsigned i=0;i<100;++i)assert(cache.Resolve(vs,ps,4,limits,actual,error));
 assert(cache.stats.lowerings==1 && cache.stats.hits==100);
 assert(actual.pixel==expected.pixel && actual.geometry==expected.geometry);
 assert(actual.input_components==expected.input_components && actual.output_components==expected.output_components);
 auto changed=ps;Emit(changed,0,{});
 cache.entries_.front().hash=Gen5GeometryProgramCache::Hash(vs,changed);
 assert(cache.Resolve(vs,changed,4,limits,actual,error));
 assert(cache.stats.lowerings==2 && cache.stats.hits==100);
 assert(LowerGen5BarycentricsWithGeometry(vs,changed,4,limits,expected,error));
 assert(actual.pixel==expected.pixel && actual.geometry==expected.geometry);
 ps.assign(1,0);vs.assign(1,0); // Cache owns its inputs; it never keeps these spans.
 auto original_vs=vertex(),original_ps=pixel();
 assert(cache.Resolve(original_vs,changed,4,limits,actual,error));
 auto low=limits;low.output_components=1;
 const auto preserved=actual.pixel;
 assert(!cache.Resolve(original_vs,changed,4,low,actual,error));
 assert(actual.pixel==preserved && cache.stats.failures==1);
 assert(cache.Resolve(original_vs,changed,5,limits,actual,error));
 assert(cache.stats.lowerings==4);
 assert(cache.Count()==3 && cache.Bytes()<=Gen5GeometryProgramCache::MaxBytes);
 cache.Clear();assert(cache.Count()==0 && cache.Bytes()==0);
}
''')

    def test_bounded_retention_and_unmodified_fallback(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n'+
          '#include "'+(ROOT/'src/executor/ps5_desktop/gen5_geometry_program_cache.h').as_posix()+'"\n'+
          FIXTURE+r'''
int main() {
 struct PresenterReset { Gen5GeometryProgramCache geometry_programs{}; } presenter;
 presenter = {};
 const auto vs=vertex(),ps=pixel();const Gen5GeometryLimits limits{128,128,1024,256,112};
 Gen5GeometryBridge expected,actual;std::string error;
 assert(LowerGen5BarycentricsWithGeometry(vs,ps,4,limits,expected,error));
 for(auto budget:{0u,1u,256u}) {
  Gen5GeometryProgramCache tiny(2,budget);
  assert(tiny.Resolve(vs,ps,4,limits,actual,error));
  assert(tiny.Resolve(vs,ps,4,limits,actual,error));
  assert(actual.pixel==expected.pixel && actual.geometry==expected.geometry);
  assert(tiny.Count()==0 && tiny.Bytes()==0 && tiny.stats.refusals==2);
 }
 Gen5GeometryProgramCache bounded(2);
 for(unsigned i=0;i<3;++i)assert(bounded.Resolve(vs,ps,4+i,limits,actual,error));
 assert(bounded.Count()==2 && bounded.stats.evictions==1);
 assert(bounded.Resolve(vs,ps,5,limits,actual,error));assert(bounded.stats.hits==1);
 assert(bounded.Resolve(vs,ps,4,limits,actual,error));assert(bounded.stats.lowerings==4);
 assert(bounded.Bytes()<=Gen5GeometryProgramCache::MaxBytes);
}
''')

    def test_real_selector_is_ps5_title_scoped_and_fallback_kept(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        self.assertIn('presenter.geometry_program_reuse = g_pipeline_cache_title == "PPSA28997" && explicit_pipeline_bundle;',source)
        self.assertIn('draw.native_raster_domain && presenter.geometry_program_reuse',source)
        self.assertIn('if (!presenter.geometry_program_reuse) presenter.geometry_programs.Clear();',source)
        self.assertIn('if (!LowerGen5BarycentricsWithGeometry(effective_vertex_spirv,effective_pixel_spirv,',source)

if __name__=='__main__':unittest.main()
