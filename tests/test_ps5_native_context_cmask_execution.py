"""Execute native-only reset defaults, CMASK and publication contracts."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
ROOT=Path(__file__).resolve().parents[1]
class NativeContextCmask(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute
    def test_metadata_admission_does_not_require_bound_shader_success(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        begin=source.index('if (enable_gen5_graphics &&\n                (metadata_only ||')
        condition=source[begin:source.index('{',begin)]
        self.execute(r'''
#include <cassert>
#include <array>
struct Stage{bool ok;};struct Draw{unsigned draw_count;};
int main(){for(bool enabled:std::array{false,true})for(bool metadata_only:std::array{false,true})
 for(bool shader_ok:std::array{false,true})for(unsigned count:std::array{0u,3u}){
 bool enable_gen5_graphics=enabled;Stage stage{shader_ok};Stage* compiled_vertex=metadata_only?nullptr:&stage;
 Stage* compiled_pixel=metadata_only?nullptr:&stage;Draw diagnostic{count};bool entered=false;
'''+condition+r'''{entered=true;}
 assert(entered==(enabled&&count!=0&&(metadata_only||shader_ok)));
 }}
''')
        self.assertIn('if (!metadata_only) {\n                compiled_vertex = probe_graphics_stage(',source)
        presenter=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        fn=execution.block(presenter,'bool ExecuteVulkanGen5Graphics(')
        self.assertLess(fn.index('color_mode==AgcColorMode::Metadata'),fn.index('LowerGen5PositionRect'))
    def test_context_seed_reset_and_legacy_isolation(self):
        header=(ROOT/'src/executor/ps5_desktop/agc_context_defaults.h').as_posix()
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        gate=execution.block(source,'if (UseFullGen5Graphics()) {\n        Lsx4::Ps5Desktop::SeedNativeAgcContext(cx_registers, false);')
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <unordered_map>
bool full=false;bool UseFullGen5Graphics(){return full;}
int main(){
 std::unordered_map<uint32_t,uint32_t> cx_registers{{0x202,0xcc0060},{0xdead,42}};
 std::unordered_map<uint32_t,uint32_t> uc_registers{{0x24a,17},{0xdead,99}};
 auto old=cx_registers;
 auto old_uc=uc_registers;
'''+gate+r'''
 assert(cx_registers==old&&uc_registers==old_uc);full=true;
'''+gate+r'''
 assert(cx_registers.at(0x202)==0xcc0060&&cx_registers.at(0xdead)==42);
 assert(uc_registers.at(0x24a)==17&&uc_registers.at(0x24b)==0&&uc_registers.at(0xdead)==99);
 assert(cx_registers.at(0xd)==0x40004000&&cx_registers.at(0x81)==0x80000000);
 assert(cx_registers.at(0x2f8)==0&&cx_registers.at(0x206)==0x43f);
 Lsx4::Ps5Desktop::SeedNativeAgcContext(cx_registers,true);
 assert(!cx_registers.contains(0xdead)&&cx_registers.at(0x202)==0xcc0010);
 for(unsigned i=0;i<16;++i)for(unsigned j=0;j<6;++j)
  assert(cx_registers.at(0x10f+i*6+j)==(j%2==0?0x3f800000u:0u));
}
''')
        self.assertIn('if (UseFullGen5Graphics() && opcode == AgcItNop &&\n            packet_register == AgcRAcbReset)',source)
        self.assertIn('if (UseFullGen5Graphics() && opcode == 0x12u)',source)
    def test_partial_cmask_edges_and_invalid_codes_are_atomic(self):
        header=(ROOT/'src/executor/ps5_desktop/agc_color_metadata.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 constexpr unsigned w=61,h=13,b=4;
 std::vector<uint8_t> mask(Gen5CmaskBytes(w,h),255),pixels(w*h*b,90);bool changed=false;
 auto set=[&](unsigned x,unsigned y,unsigned code){auto n=Gen5CmaskNibble(x,y,w);
  mask[n/2]=(mask[n/2]&~(15u<<((n%2)*4)))|(code<<((n%2)*4));};
 set(0,0,0);set(7,1,0);
 assert(ExpandGen5Cmask(w,h,b,mask,pixels,{0x11223344,0},false,changed)&&changed);
 for(unsigned y=0;y<h;++y)for(unsigned x=0;x<w;++x)for(unsigned c=0;c<b;++c)
  assert(pixels[(y*w+x)*b+c]==(((x<8&&y<8)||(x>=56&&y>=8))?uint8_t(0x11223344u>>(8*c)):90));
 pixels.assign(w*h*b,90);auto before=pixels;set(3,0,3);
 assert(!ExpandGen5Cmask(w,h,b,mask,pixels,{0,0},false,changed)&&pixels==before);
 set(3,0,15);
 assert(!ExpandGen5Cmask(w,h,b,mask,pixels,{0,0},true,changed)&&pixels==before);
 mask.assign(mask.size(),255);assert(ExpandGen5Cmask(w,h,b,mask,pixels,{0,0},true,changed)&&!changed);
 assert(Gen5CmaskBytes(1920,1080)==24576&&Gen5CmaskBytes(0,1080)==0);
 std::vector<bool> seen(Gen5CmaskBytes(2048,1024)*2,false);
 for(unsigned y=0;y<128;++y)for(unsigned x=0;x<256;++x){auto n=Gen5CmaskNibble(x,y,2048);assert(n<seen.size()&&!seen[n]);seen[n]=true;}
}
''')
    def test_block_clear_matches_pixel_oracle_all_texel_sizes_and_edges(self):
        header=(ROOT/'src/executor/ps5_desktop/agc_color_metadata.h').as_posix()
        self.execute('#include "'+header+'"\n#include <cassert>\n'+r'''
using namespace Lsx4::Ps5Desktop;
int main(){
 for(unsigned b=1;b<=8;++b)for(auto shape:{std::pair{1u,1u},std::pair{7u,9u},
     std::pair{8u,8u},std::pair{9u,7u},std::pair{61u,13u},std::pair{1025u,513u}}){
  const auto [w,h]=shape;const std::array<uint32_t,2> clear{0x7183a52f,0xc9f63402};
  std::vector<uint8_t> mask(Gen5CmaskBytes(w,h),255),actual(size_t(w)*h*b+17),expected;
  for(size_t i=0;i<actual.size();++i)actual[i]=uint8_t(i*19+7);expected=actual;
  for(unsigned ty=0;ty<(h+7)/8;++ty)for(unsigned tx=0;tx<(w+7)/8;++tx){
   auto n=Gen5CmaskNibble(tx,ty,w);unsigned code=((tx*13+ty*3)%5)<3?0:15;
   mask[n/2]=(mask[n/2]&~(15u<<((n%2)*4)))|(code<<((n%2)*4));
  }
  bool wanted=false;
  for(unsigned y=0;y<h;++y)for(unsigned x=0;x<w;++x){
   auto n=Gen5CmaskNibble(x/8,y/8,w);
   if(((mask[n/2]>>((n%2)*4))&15)!=0)continue;
   wanted=true;
   for(unsigned c=0;c<b;++c)expected[5+(size_t(y)*w+x)*b+c]=uint8_t(clear[c/4]>>((c%4)*8));
  }
  bool changed=false;
  assert(ExpandGen5Cmask(w,h,b,mask,std::span<uint8_t>(actual).subspan(5,size_t(w)*h*b),clear,false,changed));
  assert(changed==wanted && actual==expected); // including unaligned guards
  auto bad=Gen5CmaskNibble((w-1)/8,(h-1)/8,w);mask[bad/2]=(mask[bad/2]&~(15u<<((bad%2)*4)))|(3u<<((bad%2)*4));
  auto before=actual;
  assert(!ExpandGen5Cmask(w,h,b,mask,std::span<uint8_t>(actual).subspan(5,size_t(w)*h*b),clear,false,changed));
  assert(actual==before); // validate all keys before the first write
 }
}
''')

    def test_cmask_surface_before_metadata_publication(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        fn=execution.block(source,'bool MaterializeGen5Cmask(')
        self.assertLess(fn.index('std::ranges::all_of(mask,'),fn.index('surface(bytes)'))
        header=(ROOT/'src/executor/ps5_desktop/agc_color_metadata.h').as_posix()
        scratch=(ROOT/'src/executor/ps5_desktop/gen5_snapshot_scratch.h').as_posix()
        self.execute('#include "'+header+'"\n#include "'+scratch+'"\n'+r'''
#include <cassert>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <chrono>
using namespace Lsx4::Ps5Desktop;
std::string g_pipeline_cache_root;
using VulkanGen5ReadBytes=bool(*)(void*,uint64_t,void*,size_t);
using VulkanGen5WriteBytes=bool(*)(void*,uint64_t,const void*,size_t);
constexpr unsigned VK_FORMAT_UNDEFINED=0;
struct Format{unsigned vulkan,element_bytes;};
Format GetGen5RenderTargetFormat(unsigned,unsigned,unsigned){return {1,4};}
size_t Gen5GuestImageStorageBytes(unsigned,unsigned,unsigned,unsigned){return 256;}
bool TransformGen5GuestImage(bool to,std::span<const uint8_t>s,std::span<uint8_t>d,unsigned,unsigned,unsigned,unsigned,bool=false){std::memcpy(d.data(),s.data(),256);return true;}
struct VulkanGen5GraphicsDraw{AgcColorMetadata color_metadata;uint64_t target_address=4096;
 bool native_raster_domain=false;
 unsigned target_format=10,target_number_type=0,target_channel_order=0,target_width=8,target_height=8,target_tile_mode=0;};
struct Memory{std::array<uint8_t,256> surface;std::array<uint8_t,4096> mask;
 bool reject_surface=false,reject_read=false;std::vector<unsigned>writes;std::vector<uint64_t> reads;Memory(){surface.fill(90);mask.fill(255);mask[0]&=0xf0;}};
bool Read(void*o,uint64_t a,void*d,size_t n){auto&m=*static_cast<Memory*>(o);
 m.reads.push_back(a);
 if(a==4096&&n==256){if(m.reject_read){memset(d,0x53,13);return false;}memcpy(d,m.surface.data(),n);return true;}
 if(a==8192&&n==4096){memcpy(d,m.mask.data(),n);return true;}return false;}
bool Write(void*o,uint64_t a,const void*s,size_t n){auto&m=*static_cast<Memory*>(o);
 if(a==4096&&n==256){m.writes.push_back(1);if(m.reject_surface)return false;memcpy(m.surface.data(),s,n);return true;}
 if(a==8192&&n==4096){m.writes.push_back(2);assert(m.surface[0]==0x44);memcpy(m.mask.data(),s,n);return true;}return false;}
'''+fn+r'''
int main(){
 const auto folder=std::filesystem::temp_directory_path()/(
  "lsx4-cmask-scratch-test-"+std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()));
 assert(std::filesystem::create_directory(folder));g_pipeline_cache_root=folder.string();
 {std::ofstream marker(folder/"diag-ps5-metadata-scratch");assert(marker);}
 VulkanGen5GraphicsDraw d;auto&meta=d.color_metadata;meta.cmask=meta.cmask_layout=meta.simple_surface=true;
 meta.cmask_address=8192;meta.clear_words={0x11223344,0};Memory m;
 assert(MaterializeGen5Cmask(d,Read,Write,&m)&&(m.writes==std::vector<unsigned>{1,2})&&m.mask[0]==255);
 m=Memory{};m.mask.fill(255);
 assert(MaterializeGen5Cmask(d,Read,Write,&m)&&m.writes.empty()&&(m.reads==std::vector<uint64_t>{8192}));
 m=Memory{};m.reject_surface=true;assert(!MaterializeGen5Cmask(d,Read,Write,&m)&&m.mask[0]==0xf0);
 m=Memory{};m.mask[0]=0xf3;assert(!MaterializeGen5Cmask(d,Read,Write,&m)&&m.writes.empty());
 m=Memory{};meta.cmask_address=4096;assert(!MaterializeGen5Cmask(d,Read,Write,&m)&&m.writes.empty());
 meta.cmask_address=8192;meta.cmask_layout=false;assert(!MaterializeGen5Cmask(d,Read,Write,&m));
 // Execute the same production body through the opt-in native scratch route,
 // including repeated fresh contents and partial failed source admission.
 meta.cmask_layout=true;d.native_raster_domain=true;
 for(unsigned repeat=0;repeat<4;++repeat){m=Memory{};m.surface.fill(uint8_t(71+repeat));
  assert(MaterializeGen5Cmask(d,Read,Write,&m)&&(m.writes==std::vector<unsigned>{1,2}));
  assert(m.surface[0]==0x44&&m.surface[7]==0x11&&m.mask[0]==255);}
 m=Memory{};m.reject_read=true;auto before=m.surface;
 assert(!MaterializeGen5Cmask(d,Read,Write,&m)&&m.surface==before&&m.writes.empty()&&m.mask[0]==0xf0);
 m=Memory{};m.reject_surface=true;assert(!MaterializeGen5Cmask(d,Read,Write,&m)&&m.mask[0]==0xf0);
 m=Memory{};m.mask[0]=0xf3;assert(!MaterializeGen5Cmask(d,Read,Write,&m)&&m.writes.empty());
 std::filesystem::remove_all(folder); // fresh, explicitly created test-only directory
}
''')
if __name__=='__main__':unittest.main()
