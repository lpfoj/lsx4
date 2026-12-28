"""Execute the actual generated GS including its bounded diagnostic stores."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class PositionObserver(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_positions_bounds_and_output_equivalence(self):
        header = (ROOT/'funnel-arm/src/shader_recompiler/backend/spirv/manual_interpolation_geometry.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
using namespace Shader::Backend::SPIRV;
using namespace Shader::Backend::SPIRV::ManualInterpolationDetail;
Words vertex() {
 Words w{0x07230203,0x10300,0,100,0};Emit(w,15,{0,90,0x6e69616d,0,8,10});
 Emit(w,71,{4,2});Emit(w,72,{4,0,11,0});Emit(w,71,{10,30,0});
 Emit(w,22,{1,32});Emit(w,23,{2,1,4});Emit(w,30,{4,2});
 Emit(w,32,{5,3,4});Emit(w,32,{6,3,2});Emit(w,59,{5,8,3});Emit(w,59,{6,10,3});return w;
}
Words pixel() {
 Words w{0x07230203,0x10300,0,100,0};Emit(w,15,{4,90,0x6e69616d,0,7});
 Emit(w,71,{7,30,0});Emit(w,71,{7,5285});Emit(w,22,{1,32});Emit(w,23,{2,1,4});
 Emit(w,21,{3,32,0});Emit(w,43,{3,4,3});Emit(w,28,{5,2,4});
 Emit(w,32,{6,1,5});Emit(w,59,{6,7,1});return w;
}
struct Result {std::vector<Words> emitted;Words trace;};
Result run(const Words& code,unsigned length,unsigned primitive) {
 Module m;assert(m.Parse(code,3));
 std::map<unsigned,Words> values,memory;
 struct Pointer {unsigned var,offset;};std::map<unsigned,Pointer> pointers;
 std::map<unsigned,size_t> labels;std::vector<unsigned> outputs;unsigned trace=0;
 for(auto v:m.variables) {
  const auto& n=m.Get(v);memory[v]=Words(12,0);pointers[v]={v,0};
  if(n.storage==1) {
   if(n.builtin==7)memory[v]={primitive};
   else for(unsigned k=0;k<12;++k)memory[v][k]=(n.location==UINT32_MAX?0x3f000000:0x7fc01234)+k;
  }
  if(n.storage==3)outputs.push_back(v);
  if(n.storage==12){trace=v;memory[v]=Words(length*4,0xcdcdcdcd);}
 }
 for(size_t at=0;at<m.instructions.size();++at) {
  const auto& w=m.instructions[at];auto op=w[0]&0xffff;
  if(op==248)labels[w[1]]=at;
  if(op==43)values[w[2]]={w[3]};
  if(op==44)for(size_t i=3;i<w.size();++i)values[w[2]].push_back(values.at(w[i])[0]);
 }
 Result result;bool body=false;
 for(size_t at=0;at<m.instructions.size();++at) {
  const auto& w=m.instructions[at];auto op=w[0]&0xffff;
  if(op==54)body=true;if(!body)continue;
  if(op==65) {
   auto p=pointers.at(w[3]);for(size_t i=4;i<w.size();++i)p.offset+=values.at(w[i])[0]*4;
   pointers[w[2]]=p;
  } else if(op==61) {
   const auto p=pointers.at(w[3]);const auto& data=memory.at(p.var);
   const unsigned count=m.Get(w[1]).op==23?4:1;
   assert(p.offset+count<=data.size());
   values[w[2]]=Words(data.begin()+p.offset,data.begin()+p.offset+count);
  } else if(op==62) {
   const auto p=pointers.at(w[1]);const auto& v=values.at(w[2]);
   assert(p.offset+v.size()<=memory.at(p.var).size());
   std::copy(v.begin(),v.end(),memory.at(p.var).begin()+p.offset);
  } else if(op==68)values[w[2]]={length};
  else if(op==134)values[w[2]]={values.at(w[3])[0]/values.at(w[4])[0]};
  else if(op==132)values[w[2]]={values.at(w[3])[0]*values.at(w[4])[0]};
  else if(op==128)values[w[2]]={values.at(w[3])[0]+values.at(w[4])[0]};
  else if(op==176)values[w[2]]={values.at(w[3])[0]<values.at(w[4])[0]?1u:0u};
  else if(op==250)at=labels.at(values.at(w[1])[0]?w[2]:w[3]);
  else if(op==249)at=labels.at(w[1]);
  else if(op==218) {
   Words emitted;for(auto v:outputs)emitted.insert(emitted.end(),memory.at(v).begin(),memory.at(v).end());
   result.emitted.push_back(emitted);
   for(auto v:outputs)std::fill(memory[v].begin(),memory[v].end(),0xdeadbeef);
  } else assert(op==54 || op==248 || op==247 || op==219 || op==253 || op==56);
 }
 if(trace)result.trace=memory.at(trace);return result;
}
int main() {
 ManualInterpolationGeometry normal,observed;std::string error;
 assert(LowerManualInterpolationWithGeometry(vertex(),pixel(),3,{128,128,1024,256,128},normal,error));
 assert(LowerManualInterpolationWithGeometry(vertex(),pixel(),3,{128,128,1024,256,128},observed,error,true));
 const auto baseline=run(normal.geometry,0,0);
 for(auto length:{1u,2u,3u,4u,6u,9u})for(auto primitive:{0u,1u,2u,3u,0xffffffffu}) {
  auto r=run(observed.geometry,length,primitive);assert(r.emitted==baseline.emitted);
  for(unsigned i=0;i<length*4;++i) {
   const bool written=primitive<length/3 && i>=primitive*12 && i<primitive*12+12;
   assert(r.trace[i]==(written?0x3f000000+i-primitive*12:0xcdcdcdcd));
  }
 }
}
''')

    def test_lifetime_and_inactive_draw_contract(self):
        renderer = ROOT/'funnel-arm/src/video_core/renderer_vulkan'
        raster = (renderer/'vk_rasterizer.cpp').read_text()
        scheduler = (renderer/'vk_scheduler.cpp').read_text()
        self.assertIn('position_capture_count < 4', raster)
        self.assertIn('remaining_character ? position_capture_count < 14', raster)
        self.assertIn('position_capture_epoch == epoch', raster)
        indirect = execution.block(raster, 'void Rasterizer::DrawIndirect(')
        self.assertIn('pipeline->BindPositionObserver', indirect)
        natural_end = execution.block(scheduler, 'void Scheduler::EndRendering(')
        self.assertLess(natural_end.index('current_cmdbuf.endRendering()'),
                        natural_end.index('geometry_position_readbacks'))
        self.assertIn('DeferOperation(std::move(retire))', natural_end)
        self.assertNotIn('Finish(', natural_end)
        self.assertNotIn('Flush(', natural_end)

    def test_remaining_character_selection(self):
        header = (ROOT/'funnel-arm/src/video_core/renderer_vulkan/character_position_diagnostic.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <initializer_list>
int main() {
 using Vulkan::IsRemainingCharacterPositionDiagnostic;
 for (auto n:{3375u,4332u,1098u,3255u})
  assert(IsRemainingCharacterPositionDiagnostic(0xca23f108u,0x03c48db6u,n));
 for (auto n:{7176u,3966u,2892u,2910u})
  assert(IsRemainingCharacterPositionDiagnostic(0x65470535u,0x14819dbfu,n));
 assert(IsRemainingCharacterPositionDiagnostic(0xf418cff8u,0x14819dbfu,1248));
 for (auto n:{0u,1u,3u,3720u,5745u,8192u,0xffffffffu})
  assert(!IsRemainingCharacterPositionDiagnostic(0xca23f108u,0x03c48db6u,n));
 assert(!IsRemainingCharacterPositionDiagnostic(0xca23f108u,0x14819dbfu,3375));
 assert(!IsRemainingCharacterPositionDiagnostic(0x65470535u,0x03c48db6u,7176));
 assert(!IsRemainingCharacterPositionDiagnostic(0u,0x14819dbfu,1248));
}
''')

    def test_character_inputs_are_post_draw_bounded_readback(self):
        raster = (ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_rasterizer.cpp').read_text()
        draw = execution.block(raster, 'void Rasterizer::Draw(')
        capture = draw[draw.index('static const bool character_inputs_enabled'):]
        capture = capture[:capture.index('if (executor_gpu_probe_selected && !executor_gpu_probe_late)')]
        self.assertLess(draw.index('cmdbuf.drawIndexed('), draw.index('character_inputs_enabled'))
        self.assertLess(draw.index('QueueGeometryPositionReadback('), draw.index('character_inputs_enabled'))
        self.assertIn('!character_inputs_spent && position_capture', capture)
        self.assertIn('regs.num_indices == 3255', capture)
        self.assertIn('character_inputs_spent = true', capture)
        self.assertIn('copies.size() >= 10', capture)
        self.assertIn('bytes > 512 * 1024', capture)
        self.assertIn('4 * 1024 * 1024', capture)
        self.assertIn('scheduler.DeferOperation([download, copies = std::move(copies)', capture)
        self.assertIn('InvalidateMappedRange', capture)
        self.assertIn('std::fopen(path, "wbx")', capture)
        for forbidden in ('Finish(', 'FlushPending', 'FindBuffer(', 'ObtainBuffer(', 'WriteMemory('):
            self.assertNotIn(forbidden, capture)


if __name__ == '__main__':
    unittest.main()
