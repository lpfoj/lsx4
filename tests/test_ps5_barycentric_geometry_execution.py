"""Execute the production geometry bridge, including its emitted load/store program."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class GeometryBarycentricExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_actual_bridge_preserves_all_vertices_and_rejects_unsupported_interfaces(self):
        self.execute('#include "'+(ROOT/'src/executor/ps5_desktop/gen5_barycentric_geometry.h').as_posix()+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
using namespace Lsx4::Ps5Desktop::BaryGeometryDetail;
Words vertex() {
 Words w{0x07230203,0x10300,0,100,0};
 Emit(w,15,{0,90,0x6e69616d,0,8,10,11});
 Emit(w,71,{4,2});Emit(w,72,{4,0,11,0});Emit(w,71,{10,30,0});Emit(w,71,{11,30,1});
 Emit(w,22,{1,32});Emit(w,23,{2,1,4});Emit(w,30,{4,2});
 Emit(w,32,{5,3,4});Emit(w,32,{6,3,2});Emit(w,59,{5,8,3});
 Emit(w,59,{6,10,3});Emit(w,59,{6,11,3});return w;
}
Words pixel() {
 Words w{0x07230203,0x10300,0,100,0};
 Emit(w,17,{1});Emit(w,17,{5284});Emit(w,15,{4,90,0x6e69616d,0,7,10,11,13});
 Emit(w,71,{7,30,0});Emit(w,71,{7,5285});Emit(w,71,{10,11,5286});Emit(w,71,{11,11,5287});
 Emit(w,71,{13,30,1});
 Emit(w,22,{1,32});Emit(w,23,{2,1,4});Emit(w,21,{3,32,0});Emit(w,43,{3,4,3});
 Emit(w,28,{5,2,4});Emit(w,32,{6,1,5});Emit(w,59,{6,7,1});
 Emit(w,23,{8,1,3});Emit(w,32,{9,1,8});Emit(w,59,{9,10,1});Emit(w,59,{9,11,1});
 Emit(w,32,{12,1,2});Emit(w,59,{12,13,1});return w;
}
int main() {
 const auto vs=vertex(),ps=pixel();Gen5GeometryBridge out;std::string error;
 const Gen5GeometryLimits limits{128,128,1024,256,112};
 assert(LowerGen5BarycentricsWithGeometry(vs,ps,4,limits,out,error));
 assert(out.input_components==12 && out.fragment_components==24 && out.output_components==28);
 for(auto prim:{4u,5u,6u})assert(LowerGen5BarycentricsWithGeometry(vs,ps,prim,limits,out,error));
 const auto original=out.geometry;
 for(auto prim:{0u,1u,2u,7u,10u}) {
  assert(!LowerGen5BarycentricsWithGeometry(vs,ps,prim,limits,out,error));assert(out.geometry==original);
 }
 for(unsigned which=0;which<5;++which) {
  auto low=limits;
  if(which==0)low.input_components=11;
  if(which==1)low.output_components=27;
  if(which==2)low.total_output_components=83;
  if(which==3)low.output_vertices=2;
  if(which==4)low.fragment_input_components=23;
  assert(!LowerGen5BarycentricsWithGeometry(vs,ps,4,low,out,error));assert(out.geometry==original);
 }
 auto bad=ps;Emit(bad,71,{7,16});assert(!LowerGen5BarycentricsWithGeometry(vs,bad,4,limits,out,error));
 bad=ps;Emit(bad,71,{13,14});assert(!LowerGen5BarycentricsWithGeometry(vs,bad,4,limits,out,error));
 assert(error=="barycentric-geometry-flat-provoking-vertex");
 bad=ps;bad.pop_back();assert(!LowerGen5BarycentricsWithGeometry(vs,bad,4,limits,out,error));
 bad=ps;Emit(bad,71,{13,30,31});assert(!LowerGen5BarycentricsWithGeometry(vs,bad,4,limits,out,error));
 bad=vs;Emit(bad,72,{4,1,11,3});assert(!LowerGen5BarycentricsWithGeometry(bad,ps,4,limits,out,error));
 // Pure instruction evaluation: different raw packed bit patterns at all three
 // vertices must survive unchanged at EVERY emitted vertex, including NaN bits.
 Module module;assert(module.Parse(out.geometry,3));
 std::map<uint32_t,Words> values,memory;
 struct Pointer{uint32_t var,offset;};std::map<uint32_t,Pointer> pointers;
 std::vector<std::map<uint32_t,Words>> emitted;
 std::map<uint32_t,uint32_t> output_locations;uint32_t position=0;
 for(auto var:module.variables) {
  const auto& n=module.Get(var);const auto type=module.Pointee(n);
  memory[var]=Words(12,0);pointers[var]={var,0};
  if(n.storage==1) for(unsigned k=0;k<12;++k)
   memory[var][k]=(n.location==UINT32_MAX?0x3f000000u:n.location==0?0x7fc01234u:0xff123456u)+k;
  if(n.storage==3) {
   if(n.location==UINT32_MAX)position=var;
   else output_locations[n.location]=var;
  }
 }
 bool body=false;
 for(const auto& w:module.instructions) {
  auto op=w[0]&0xffff;
  if(op==43)values[w[2]]={w[3]};
  if(op==44){auto& v=values[w[2]];for(unsigned i=3;i<w.size();++i)v.push_back(values.at(w[i])[0]);}
  if(op==54)body=true;
  if(!body)continue;
  if(op==65) {
   auto ptr=pointers.at(w[3]);for(unsigned i=4;i<w.size();++i)ptr.offset+=values.at(w[i])[0]*4;
   pointers[w[2]]=ptr;
  }else if(op==61) {
   auto p=pointers.at(w[3]);const auto& m=memory.at(p.var);
   values[w[2]]=Words(m.begin()+p.offset,m.begin()+p.offset+4);
  }else if(op==62) {
   auto p=pointers.at(w[1]);const auto& v=values.at(w[2]);
   std::copy(v.begin(),v.end(),memory.at(p.var).begin()+p.offset);
  }else if(op==218) {
   emitted.push_back(memory);
   for(auto var:module.variables)if(module.Get(var).storage==3)std::fill(memory[var].begin(),memory[var].end(),0xdeadbeefu);
  }else assert(op==54 || op==248 || op==219 || op==253 || op==56);
 }
 assert(emitted.size()==3);
 for(unsigned vertex=0;vertex<3;++vertex) {
  for(unsigned k=0;k<12;++k)assert(emitted[vertex].at(output_locations.at(0))[k]==0x7fc01234u+k);
  for(unsigned k=0;k<4;++k) {
   assert(emitted[vertex].at(position)[k]==0x3f000000u+vertex*4+k);
   assert(emitted[vertex].at(output_locations.at(5))[k]==0xff123456u+vertex*4+k);
  }
  for(auto loc:{3u,4u})for(unsigned k=0;k<3;++k)
   assert(emitted[vertex].at(output_locations.at(loc))[k]==(k==vertex?0x3f800000u:0u));
 }
 for(std::size_t at=5;at<out.pixel.size();at+=out.pixel[at]>>16) {
  auto op=out.pixel[at]&0xffff;
  assert(!(op==17 && out.pixel[at+1]==5284));
  assert(!(op==71 && out.pixel[at+2]==5285));
 }
}
''')

    def test_geometry_capability_requires_all_facts(self):
        source=(ROOT/'funnel-arm/src/video_core/renderer_vulkan/vk_capability_profile.h').read_text()
        self.execute('#include <cassert>\n'+execution.block(source,'constexpr bool GeometryBarycentricBridgeAvailable(')+r'''
int main(){for(unsigned b=0;b<16;++b)
 assert(GeometryBarycentricBridgeAvailable(b&1,b&2,b&4,b&8)==(b==15));}
''')


if __name__=='__main__':unittest.main()
