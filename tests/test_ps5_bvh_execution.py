"""Execute the production bounded descriptor and emitted BVH instruction stream."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]
GEN5 = ROOT / 'third_party/gen5_shader_translator/src/graphics/shader/recompiler'

class BvhExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_descriptor_bounds_and_no_partial_publication(self):
        header = (GEN5/'BvhDescriptor.h').read_text()
        self.execute(header + r'''
#include <cassert>
using namespace Libs::Graphics::ShaderRecompiler;
int main(){std::array<uint32_t,8> w{0x123456,0,1,0x80000000};
 BvhDescriptorRange r{9,9,9};assert(DecodeBoundedBvhDescriptor(w,4,r));
 assert(r.address==0x12345600ull&&r.bytes==128&&r.last_block==1);
 w[2]=0x3fffff;assert(DecodeBoundedBvhDescriptor(w,4,r)&&r.bytes==0x10000000);
 auto old=r;w[2]++;assert(!DecodeBoundedBvhDescriptor(w,4,r)&&r.bytes==old.bytes);
 w[2]=0;w[3]=0x80000001;assert(!DecodeBoundedBvhDescriptor(w,4,r));
 w[3]=0x70000000;assert(!DecodeBoundedBvhDescriptor(w,4,r));
 w[3]=0x80000000;assert(!DecodeBoundedBvhDescriptor(w,8,r));
 w[0]=0xffffffff;w[1]=0xff;w[2]=4;assert(!DecodeBoundedBvhDescriptor(w,4,r));
 w[0]=0;w[1]=0;assert(!DecodeBoundedBvhDescriptor(w,4,r));}
''')

    def test_emitted_boxes_triangles_aliases_invalid_and_inactive_lanes(self):
        internal = (GEN5/'spirvEmitter/spirvEmitterInternal.h').read_text()
        templates = internal[internal.index('template <typename Fn>\nvoid EmitIfCondition'):internal.index('} // namespace Libs::Graphics::ShaderRecompiler::Spirv::Emitter', internal.index('template <typename Fn>\nvoid EmitIfCondition'))]
        body = (GEN5/'spirvEmitter/spirvEmitterBvh.h').read_text()
        body = body[body.index('namespace Libs::Graphics'):body.rindex('#endif')]
        self.execute(r'''
#include <array>
#include <bit>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <initializer_list>
#include <map>
#include <utility>
#include <vector>
namespace Libs::Graphics::ShaderRecompiler::Spirv::Emitter {
enum {OpSelect=169,OpExtInst=12,OpIAdd=128,OpISub=130,OpIMul=132,OpShiftRightLogical=194,
 OpShiftLeftLogical=196,OpBitwiseAnd=199,OpBitcast=124,OpLoad=61,OpStore=62,OpDecorate=71,
 OpFMul=133,OpFSub=131,OpFAdd=129,OpFNegate=127,OpLogicalOr=166,OpLogicalAnd=167,
 OpLogicalNot=168,OpLogicalNotEqual=165,OpIEqual=170,OpINotEqual=171,OpULessThan=176,
 OpULessThanEqual=178,OpUGreaterThan=172,OpFOrdLessThan=184,OpFOrdGreaterThan=186,
 OpFOrdGreaterThanEqual=190,OpFOrdLessThanEqual=188,OpFOrdEqual=180,OpIsNan=156,OpIsInf=157,
 OpCompositeExtract=81,OpSelectionMerge=247,OpBranchConditional=250,OpBranch=249,OpLabel=248,OpPhi=245};
constexpr unsigned SelectionControlNone=0,GlslUnpackHalf2x16=62;
namespace IR {struct MemoryInfo{unsigned resource=0;}; struct Instruction {unsigned pc=0,dst=0;std::array<unsigned,1> src{};MemoryInfo memory;};}
unsigned Bits(float f){return std::bit_cast<unsigned>(f);} float Float(unsigned u){return std::bit_cast<float>(u);}
struct Builder {
 unsigned next=16;std::vector<unsigned> v=std::vector<unsigned>(100000);std::vector<std::vector<unsigned>> code;
 unsigned AllocateId(){assert(next<v.size());return next++;}
 void AddFunction(std::initializer_list<unsigned> ops){code.emplace_back(ops);}
 void AddAnnotation(std::initializer_list<unsigned> ops){assert(*ops.begin()==OpDecorate);}
};
struct Resource{std::array<unsigned,4>bvh_descriptor{};};
struct Program{struct {std::vector<Resource>buffers=std::vector<Resource>(1);}info;};
struct EmitterState{Builder builder;Program program;unsigned uint_type=1,bool_type=2,float_type=3,vec2_float_type=4,glsl_std450=5;
 std::array<unsigned,11>ray{};std::array<unsigned,4>registers{11,22,33,44};std::vector<unsigned>tree;
 std::map<unsigned,std::array<unsigned,2>> vectors;bool active=true;unsigned reads=0;};
unsigned ConstantU32(EmitterState&s,unsigned x){auto id=s.builder.AllocateId();s.builder.v[id]=x;return id;}
unsigned ConstantF32(EmitterState&s,unsigned x){return ConstantU32(s,x);}
unsigned ConstantF32Value(EmitterState&s,float x){return ConstantU32(s,Bits(x));}
unsigned EmitImageAddressValueLoad(EmitterState&s,const IR::Instruction&,unsigned,unsigned i){return ConstantU32(s,s.ray[i]);}
unsigned OffsetRegisterOperand(unsigned r,unsigned i){return r+i;}
void EmitStoreU32(EmitterState&s,unsigned r,unsigned id){s.builder.AddFunction({OpStore,100000+r,id});}
unsigned EmitExecActiveBool(EmitterState&s){return ConstantU32(s,s.active);}
unsigned EmitStorageBufferElementInBounds(EmitterState&s,const IR::MemoryInfo&,unsigned index,unsigned){
 auto id=s.builder.AllocateId();s.builder.AddFunction({OpULessThan,2,id,index,ConstantU32(s,unsigned(s.tree.size()))});return id;}
unsigned EmitMemoryElementPointer(EmitterState&s,const IR::MemoryInfo&,unsigned index,unsigned){
 auto id=s.builder.AllocateId();s.builder.AddFunction({OpIAdd,1,id,index,ConstantU32(s,200000)});return id;}
float Half(unsigned h){auto sign=(h&0x8000)?-1.0f:1.0f;auto e=(h>>10)&31,m=h&1023;
 if(e==31)return m?NAN:sign*INFINITY;return sign*std::ldexp(e?1.0f+float(m)/1024.0f:float(m)/1024.0f,e?int(e)-15:-14);}
void Run(EmitterState&s){auto&v=s.builder.v;auto&code=s.builder.code;std::map<unsigned,size_t> labels;
 for(size_t i=0;i<code.size();++i)if(code[i][0]==OpLabel)labels[code[i][1]]=i;
 unsigned label=0,pred=0;
 for(size_t pc=0;pc<code.size();++pc){auto&p=code[pc];auto op=p[0];
  if(op==OpLabel){label=p[1];continue;}if(op==OpSelectionMerge)continue;
  if(op==OpBranch||op==OpBranchConditional){pred=label;pc=labels.at(op==OpBranch?p[1]:(v[p[1]]?p[2]:p[3]))-1;continue;}
  if(op==OpStore){assert(p[1]>=100000&&p[1]<100004);s.registers[p[1]-100000]=v[p[2]];continue;}
  auto id=p[2];auto x=v[p[3]],y=p.size()>4?v[p[4]]:0;auto f=Float(x),g=Float(y);
  switch(op){case OpPhi:v[id]=pred==p[4]?v[p[3]]:v[p[5]];break;
  case OpLoad:assert(x>=200000&&x-200000<s.tree.size());++s.reads;v[id]=s.tree[x-200000];break;
  case OpSelect:v[id]=x?v[p[4]]:v[p[5]];break;case OpBitcast:v[id]=x;break;
  case OpIAdd:v[id]=x+y;break;case OpISub:v[id]=x-y;break;case OpIMul:v[id]=x*y;break;
  case OpShiftRightLogical:v[id]=x>>(y&31);break;case OpShiftLeftLogical:v[id]=x<<(y&31);break;
  case OpBitwiseAnd:v[id]=x&y;break;case OpFAdd:v[id]=Bits(f+g);break;
  case OpFSub:v[id]=Bits(f-g);break;case OpFMul:v[id]=Bits(f*g);break;case OpFNegate:v[id]=Bits(-f);break;
  case OpLogicalAnd:v[id]=x&&y;break;case OpLogicalOr:v[id]=x||y;break;case OpLogicalNot:v[id]=!x;break;
  case OpLogicalNotEqual:case OpINotEqual:v[id]=x!=y;break;case OpIEqual:v[id]=x==y;break;
  case OpULessThan:v[id]=x<y;break;case OpULessThanEqual:v[id]=x<=y;break;case OpUGreaterThan:v[id]=x>y;break;
  case OpFOrdLessThan:v[id]=f<g;break;case OpFOrdLessThanEqual:v[id]=f<=g;break;
  case OpFOrdGreaterThan:v[id]=f>g;break;case OpFOrdGreaterThanEqual:v[id]=f>=g;break;case OpFOrdEqual:v[id]=f==g;break;
  case OpIsNan:v[id]=std::isnan(f);break;case OpIsInf:v[id]=std::isinf(f);break;
  case OpCompositeExtract:v[id]=s.vectors.at(p[3])[p[4]];break;
  case OpExtInst:{auto a=v[p[5]],c=p.size()>6?v[p[6]]:0;
   switch(p[4]){case 4:v[id]=Bits(std::fabs(Float(a)));break;case 38:v[id]=a<c?a:c;break;
    case 37:v[id]=Bits(std::fmin(Float(a),Float(c)));break;case 40:v[id]=Bits(std::fmax(Float(a),Float(c)));break;
    case 62:s.vectors[id]={Bits(Half(a&65535)),Bits(Half(a>>16))};break;default:assert(false);}break;}
  default:assert(false);}
 }
}
''' + templates + '}\n' + body + r'''
using namespace Libs::Graphics::ShaderRecompiler::Spirv::Emitter;
EmitterState Base(unsigned node,unsigned blocks=2){EmitterState s;s.tree.resize(blocks*16);
 s.program.info.buffers[0].bvh_descriptor={0x123456,0,blocks-1,0x80000000};
 s.ray={node,Bits(100),Bits(.2f),Bits(.2f),Bits(0),Bits(0),Bits(0),Bits(1),Bits(INFINITY),Bits(INFINITY),Bits(1)};return s;}
void Execute(EmitterState&s){IR::Instruction i;EmitBvhIntersectRay(s,i);Run(s);}
void TriangleTree(EmitterState&s){const std::array<float,15> p{0,0,1, 1,0,1, 0,1,1, 1,1,1, 0,2,1};
 for(unsigned i=0;i<15;++i)s.tree[i]=Bits(p[i]);}
int main(){
 auto s=Base(0);TriangleTree(s);Execute(s);assert(s.registers[3]==1);
 assert(std::fabs(Float(s.registers[0])/Float(s.registers[1])-1)<1e-5f);
 s=Base(0);TriangleTree(s);s.ray[2]=Bits(2);Execute(s);assert(s.registers[0]==0x7f800000&&s.registers[3]==0);
 s=Base(0);TriangleTree(s);s.ray[5]=Bits(1);s.ray[7]=Bits(0);Execute(s);assert(s.registers[3]==0);
 for(auto node:{6u,7u,0xfffffff8u,13u}){s=Base(node,1);Execute(s);assert(s.reads==0);}
 s=Base(0);TriangleTree(s);s.ray[2]=Bits(NAN);Execute(s);assert(s.reads==0);
 s=Base(0);TriangleTree(s);s.active=false;auto before=s.registers;Execute(s);assert(s.registers==before&&s.reads==0);
 // Full boxes with deliberately reversed distances: sorting must reorder IDs.
 s=Base(5);s.ray[2]=Bits(0);s.ray[3]=Bits(0);
 for(unsigned child=0;child<4;++child){s.tree[child]=100+child;auto z=float(4-child);
  std::array<float,6> box{-1,-1,z,1,1,z+1};for(unsigned c=0;c<6;++c)s.tree[4+child*6+c]=Bits(box[c]);}
 auto unsorted=s;Execute(unsorted);assert((unsorted.registers==std::array<unsigned,4>{100,101,102,103}));
 s.program.info.buffers[0].bvh_descriptor[1]|=0x80000000;Execute(s);assert((s.registers==std::array<unsigned,4>{103,102,101,100}));
 // Half boxes, signed axes, all children equal preserve original ordering.
 s=Base(4,1);s.ray[2]=Bits(0);s.ray[3]=Bits(0);
 for(unsigned child=0;child<4;++child){s.tree[child]=child+10;
  s.tree[4+child*3]=0xbc00bc00;s.tree[5+child*3]=0x3c003c00;s.tree[6+child*3]=0x40003c00;}
 Execute(s);assert((s.registers==std::array<unsigned,4>{10,11,12,13}));
}
''')

    def test_actual_mimg_decoder_captured_nsa_and_rejections(self):
        source = (GEN5/'ImageOps.cpp').read_text()
        decode = execution.block(source, 'bool DecodeMimg(')
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <span>
#include <string>
namespace fmt {template<class...T>std::string format(const char*,T...){return "error";}}
constexpr unsigned MaxImageNsaAddressComponents=12,ImageSampleFlagA16=1;
enum class Family{MIMG};enum class Opcode{Unsupported,ImageSample,ImageGather,ImageAtomic,
 ImageBvhIntersectRay,ImageLoad,ImageLoadMip,ImageStore,ImageStoreMip,ImageGetResinfo,ImageGetLod};
struct Instruction{unsigned pc=0,word=0,word_count=0,opcode_id=0,dmask=0,data_dwords=0,
 image_sample_flags=0,image_dimension=0,image_nsa_dwords=0,image_address_components=0,src_count=0;
 Family family{};Opcode opcode{};bool glc=false,slc=false;std::array<unsigned,12>image_nsa_addr{};
 unsigned dst=0,src0=0,src1=0,src2=0;};
struct Lookup{Opcode decoded;unsigned flags;};
const Lookup* LookupSample(unsigned){return nullptr;} const Lookup* LookupGather(unsigned){return nullptr;}
const Lookup* LookupAtomic(unsigned){return nullptr;} unsigned DecodeImageDimension(unsigned d){return d;}
unsigned CountDmaskComponents(unsigned v){unsigned n=0;for(;v;v>>=1)n+=v&1;return n;}
unsigned ImageSampleAddressComponents(unsigned,unsigned){return 3;} unsigned ImageCoordComponents(unsigned){return 3;}
void SetRawWords(Instruction&,std::span<const unsigned>,unsigned,unsigned){}
void SetUnsupported(Instruction&i,Family,unsigned,const char*){i.opcode=Opcode::Unsupported;}
bool IsSingleDmaskBit(unsigned v){return v&&(v&(v-1))==0;}
void DecodeVectorGpr(unsigned r,unsigned&v,void*){v=r;} void DecodeScalarSource(unsigned r,unsigned,unsigned&v,void*){v=r;}
''' + decode + r'''
int main(){std::array<unsigned,5> code{0xf1989f07,0x00040505,0x4442413d,0x4543403e,0x00004746};
 Instruction i;std::string e;assert(DecodeMimg(0x2190,code,0,i,&e));
 assert(i.opcode==Opcode::ImageBvhIntersectRay&&i.image_address_components==11&&i.data_dwords==4);
 assert(i.word_count==5&&i.image_nsa_dwords==3&&i.dst==5&&i.src0==5&&i.src1==16);
 assert((i.image_nsa_addr==std::array<unsigned,12>{61,65,66,68,62,64,67,69,70,71,0,0}));
 code[1]|=1u<<30;assert(DecodeMimg(0,code,0,i,&e)&&i.opcode==Opcode::Unsupported);code[1]=0x00040505;
 code[0]=(code[0]&~6u)|2;assert(DecodeMimg(0,code,0,i,&e)&&i.opcode==Opcode::Unsupported);
 code[0]=0xf1989f07;assert(!DecodeMimg(0,std::span(code).first(4),0,i,&e));
 code[0]&=~6u;code[1]=0x000405fe;assert(DecodeMimg(0,code,0,i,&e)&&i.opcode==Opcode::Unsupported);
 code[1]=0x0004fe05;assert(DecodeMimg(0,code,0,i,&e)&&i.opcode==Opcode::Unsupported);
 code[1]=0x00040505;code[0]=0xf19c9f01;assert(DecodeMimg(0,code,0,i,&e)&&i.opcode==Opcode::Unsupported);
}
''')

if __name__ == '__main__':
    unittest.main()
