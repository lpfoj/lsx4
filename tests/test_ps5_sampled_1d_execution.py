"""Execute real Gen5 dimension, binding, address-layout and scalar coordinate code."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]
GEN5=ROOT / 'third_party/gen5_shader_translator/src/graphics/shader/recompiler'

class Sampled1D(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_real_store_uses_dimension_matched_group_without_abort(self):
        ir=(GEN5/'ShaderIR.h').read_text()
        internal=(GEN5/'spirvEmitter/spirvEmitterInternal.h').read_text()
        analysis=(GEN5/'spirvEmitter/spirvEmitterAnalysis.cpp').read_text()
        ops=(GEN5/'spirvEmitter/spirvEmitterImageOps.cpp').read_text()
        self.execute(r'''
#include <cassert>
#include <cstdint>
#include <vector>
#include <initializer_list>
namespace IR {
'''+execution.block(ir,'enum class DescriptorBindingKind {')+r''';
enum class ResourceKind {StorageImage,StorageImageUint};
struct Instruction {struct {ResourceKind kind;unsigned resource;}memory;unsigned pc=0;};}
'''+execution.block(internal,'enum class ImageViewKind {')+r''';
struct Builder {std::vector<unsigned> words;void AddFunction(std::initializer_list<unsigned> w){words.assign(w);}};
struct EmitterState {Builder builder;ImageViewKind view;unsigned resource=7;};
constexpr unsigned OpImageWrite=99;
'''+execution.block(analysis,'IR::DescriptorBindingKind StorageBindingKind(')+r'''
ImageViewKind StorageImageViewKind(EmitterState& s,const auto&,bool,unsigned){return s.view;}
struct Binding {unsigned array_index;};
Binding ResourceForDescriptor(EmitterState& s,IR::DescriptorBindingKind k,unsigned r){
 assert(r==s.resource);assert(k==StorageBindingKind(false,s.view)||k==StorageBindingKind(true,s.view));return {3};}
unsigned LoadStorageImageDescriptorAtIndex(EmitterState& s,unsigned r,unsigned i,bool u,ImageViewKind v){assert(r==7&&i==3&&s.view==v);return u?21:20;}
unsigned EmitImageCoordU32(EmitterState&,const auto&,ImageViewKind v){return unsigned(v);}
unsigned EmitImageStoreTexelU32(EmitterState&,const auto&){return 30;}
unsigned EmitImageStoreTexelF32(EmitterState&,const auto&){return 31;}
'''+execution.block(ops,'void EmitImageStore(')+r'''
int main(){for(auto v:{ImageViewKind::Dim1D,ImageViewKind::Dim2D,ImageViewKind::Dim2DArray,ImageViewKind::Dim3D})
 for(bool u:{false,true}){EmitterState s{{},v};IR::Instruction i{{u?IR::ResourceKind::StorageImageUint:IR::ResourceKind::StorageImage,7}};
 EmitImageStore(s,i);assert(s.builder.words==std::vector<unsigned>({99,u?21u:20u,unsigned(v),u?30u:31u}));}}
''')

    def test_same_sampler_source_has_distinct_compare_and_color_descriptors(self):
        ir=(GEN5/'ShaderIR.h').read_text()
        tracking=(GEN5/'ResourceTracking.cpp').read_text()
        self.execute(r'''
#include <cassert>
#include <cstdint>
#include <vector>
#include <algorithm>
'''+execution.block(ir,'struct SamplerResource {')+r''';
struct Instruction {struct {unsigned sampler_source;}memory;unsigned pc;bool compare;};
bool IsDepthCompare(const Instruction& i){return i.compare;}
struct ShaderInfo {static constexpr unsigned MaxSamplers=4;};
struct Tracker {struct {std::vector<SamplerResource> samplers;}m_info;
'''+execution.block(tracking,'uint32_t AddSampler(')+r'''};
int main(){Tracker t;assert(t.AddSampler({{5},10,false})==0);
 assert(t.AddSampler({{5},20,true})==1);assert(t.AddSampler({{5},2,false})==0);
 assert(t.m_info.samplers.size()==2&&!t.m_info.samplers[0].depth_compare&&t.m_info.samplers[1].depth_compare);
 assert(t.m_info.samplers[0].first_use_pc==2&&t.m_info.samplers[1].first_use_pc==20);
 assert(t.AddSampler({{6},1,false})==2&&t.AddSampler({{7},1,false})==3);
 assert(t.AddSampler({{8},1,true})==UINT32_MAX&&t.m_info.samplers.size()==4);}
''')

    def test_appended_binding_abi_and_mixed_image_classification(self):
        ir=(GEN5/'ShaderIR.h').read_text()
        decoder=(GEN5/'ShaderDecoder.h').read_text()
        internal=(GEN5/'spirvEmitter/spirvEmitterInternal.h').read_text()
        enums=execution.block(ir,'enum class DescriptorBindingKind {')+';'
        dim=execution.block(decoder,'enum class ImageDimension : uint32_t {')+';'
        binding=execution.block((GEN5/'BindingLayout.cpp').read_text(),'bool ImageBinding(')
        self.execute(r'''
#include <cassert>
#include <cstdint>
#include <initializer_list>
namespace Decoder {'''+dim+r'''}
namespace IR {'''+enums+r'''}
using IR::DescriptorBindingKind;
enum class ResourceKind {Image,ImageUint,StorageImage,StorageImageUint,Buffer};
struct ImageResource {ResourceKind kind;Decoder::ImageDimension dimension;bool depth_compare=false;};
'''+binding+execution.block(internal,'enum class ImageViewKind {')+';'+
execution.block(internal,'constexpr uint32_t SampledImageIndex(')+
execution.block(internal,'constexpr IR::DescriptorBindingKind SampledBindingKind(')+r'''
int main(){
 static_assert(unsigned(DescriptorBindingKind::UserData)==17);
 static_assert(unsigned(DescriptorBindingKind::Sampled1D)==18);
 static_assert(unsigned(DescriptorBindingKind::SampledUint1D)==19);
 using D=Decoder::ImageDimension;using K=DescriptorBindingKind;
 for(bool integer:{false,true}){
  K k{};assert(ImageBinding({integer?ResourceKind::ImageUint:ResourceKind::Image,D::Dim1D},k));
  assert(k==(integer?K::SampledUint1D:K::Sampled1D));
  assert(SampledBindingKind(integer,ImageViewKind::Dim1D)==k);
  assert(SampledImageIndex(integer,ImageViewKind::Dim1D)==(integer?7u:3u));
  assert(ImageBinding({integer?ResourceKind::ImageUint:ResourceKind::Image,D::Dim2D},k));
  assert(k==(integer?K::SampledUint2D:K::Sampled2D));
  assert(ImageBinding({integer?ResourceKind::StorageImageUint:ResourceKind::StorageImage,D::Dim1D},k));
  assert(k==(integer?K::StorageUint1D:K::Storage1D));
 }
 for(auto d:{D::Dim2D,D::Dim2DArray,D::Dim1D}) {
  K color{},depth{};assert(ImageBinding({ResourceKind::Image,d,false},color));
  assert(ImageBinding({ResourceKind::Image,d,true},depth));assert(color!=depth);
  auto view=d==D::Dim1D?ImageViewKind::Dim1D:d==D::Dim2D?ImageViewKind::Dim2D:ImageViewKind::Dim2DArray;
  assert(SampledBindingKind(false,view,true)==depth);
  assert(SampledImageIndex(false,view,true)>=8);
 }
 K invalid{};assert(!ImageBinding({ResourceKind::ImageUint,D::Dim2D,true},invalid));
 assert(!ImageBinding({ResourceKind::Image,D::Dim3D,true},invalid));
}
''')

    def test_scalar_coordinates_keep_raw_instruction_lod_and_gradient_layout(self):
        decoder=(GEN5/'ShaderDecoder.h').read_text()
        internal=(GEN5/'spirvEmitter/spirvEmitterInternal.h').read_text()
        analysis=(GEN5/'spirvEmitter/spirvEmitterAnalysis.cpp').read_text()
        helpers=(GEN5/'spirvEmitter/spirvEmitterImageHelpers.cpp').read_text()
        enums=execution.block(decoder,'enum class ImageDimension : uint32_t {')+';'
        flags=execution.block(decoder,'enum ImageSampleFlag : uint32_t {')+';'
        view=execution.block(internal,'enum class ImageViewKind {')+';'
        layout=execution.block(internal,'struct ImageSampleLayout {')+';'
        functions=''.join(execution.block(analysis,name) for name in
            ('ImageViewKind ImageViewKindFromDimension(', 'uint32_t ImageViewCoordinateComponents('))
        functions+=''.join(execution.block(helpers,name) for name in
            ('bool HasImageSampleFlag(', 'ImageSampleLayout MakeImageSampleLayout(',
             'uint32_t EmitImageCoordF32(', 'uint32_t EmitImageLoadCoordU32(',
             'uint32_t EmitImageGradientF32('))
        self.execute(r'''
#include <cassert>
#include <cstdint>
#include <array>
#include <vector>
#include <initializer_list>
namespace Decoder {'''+enums+flags+r'''}
namespace IR {struct Instruction {std::array<unsigned,2> src{1,2};struct {
 Decoder::ImageDimension image_dimension=Decoder::ImageDimension::Dim1D;
 Decoder::ImageDimension image_address_dimension=Decoder::ImageDimension::Dim2D;
 unsigned image_sample_flags=0,image_address_components=3;}memory;};}
constexpr unsigned NoImageComponent=~0u,OpCompositeConstruct=1;
'''+view+layout+r'''
struct Builder {unsigned next=100;std::vector<std::vector<unsigned>> emitted;
 unsigned AllocateId(){return next++;}
 void AddFunction(std::initializer_list<unsigned> w){emitted.emplace_back(w);}};
struct EmitterState{Builder builder;unsigned vec2_float_type=2,vec3_float_type=3;
 unsigned vec2_uint_type=4,vec3_uint_type=5;};
unsigned EmitImageAddressFloatLoad(EmitterState&,const IR::Instruction&,unsigned,unsigned c){return 10+c;}
unsigned EmitImageAddressValueLoad(EmitterState&,const IR::Instruction&,unsigned,unsigned c){return 20+c;}
unsigned EmitZeroF32(EmitterState&){return 0;}
unsigned ConstantU32(EmitterState&,unsigned v){return v;}
'''+functions+r'''
int main(){
 EmitterState s;IR::Instruction i;using D=Decoder::ImageDimension;
 i.memory.image_sample_flags=Decoder::ImageSampleFlagLod;
 auto l=MakeImageSampleLayout(i,ImageViewKind::Dim1D);
 assert(l.coord==0&&l.lod==2); // descriptor changed dimension, instruction registers did not.
 assert(EmitImageCoordF32(s,i,l,ImageViewKind::Dim1D)==10);
 assert(EmitImageLoadCoordU32(s,i,ImageViewKind::Dim1D)==20);
 assert(EmitImageGradientF32(s,i,1)==11&&s.builder.emitted.empty());
 i.memory.image_sample_flags=Decoder::ImageSampleFlagDerivative|Decoder::ImageSampleFlagLod;
 i.memory.image_address_dimension=D::Dim1D;
 l=MakeImageSampleLayout(i,ImageViewKind::Dim1D);
 assert(l.grad_x==0&&l.grad_y==1&&l.coord==2&&l.lod==3);
 i.memory.image_address_dimension=i.memory.image_dimension=D::Dim3D;
 i.memory.image_address_components=9;
 l=MakeImageSampleLayout(i,ImageViewKind::Dim3D);
 assert(l.grad_y==3&&l.coord==6&&l.lod==9);
 EmitImageGradientF32(s,i,3);
 assert(s.builder.emitted.back()[1]==3&&s.builder.emitted.back().size()==6);
}
''')
        module=(GEN5/'spirvEmitter/spirvEmitterModule.cpp').read_text()
        self.assertIn('CapabilitySampled1D',module)
        self.assertNotIn('i % 3u',module)
        presenter=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        self.assertEqual(presenter.count('binding.kind == 18u || binding.kind == 19u'),4)
