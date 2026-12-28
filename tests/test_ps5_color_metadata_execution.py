"""Execute exact color-mode/DCC ordering without a title or optional GPU API."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]

class ColorMetadataExecution(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute

    def test_modes_coverage_and_clear_encodings(self):
        header=(ROOT/'src/executor/ps5_desktop/agc_color_metadata.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <unordered_map>
using namespace Lsx4::Ps5Desktop;
int main(){
 std::unordered_map<uint32_t,uint32_t> cx{{0x202,0xcc0020},{0x31c,0x10040730},
  {0x325,0x056d8b80},{0x3a8,0},{0x323,0x44332211},{0x324,0x88776655},
  {0x31b,0},{0x31d,0},{0x3b0,0x01dfc437},{0x3b8,0x4506c000},
  {0x8e,15},{0x200,0},{0,0},{0x2f8,0},{0x80,0},{0x206,0x43f},
  {0x10f,0x44700000},{0x110,0x44700000},{0x111,0xc4070000},{0x112,0x44070000},
  {0xc,0},{0xd,0x04380780},{0x81,0x80000000},{0x82,0x40004000},
  {0x90,0x80000000},{0x91,0x40004000},{0x292,2},{0x94,0},{0x95,0x04380780}};
 auto get=[&](uint32_t i){return cx.contains(i)?cx.at(i):0;};
 auto has=[&](uint32_t i){return cx.contains(i);};
 auto decode=[&](){return ReadAgcColorMetadata(get,has,0,1920,1080);};
 auto m=decode();assert(m.mode==AgcColorMode::Metadata && m.full_surface && m.simple_surface);
 assert(m.dcc && !m.cmask && m.dcc_address==0x56d8b8000ull);
 cx[0x202]=0xcc0060;assert(decode().mode==AgcColorMode::Metadata);
 cx[0x202]=0xcc0000;assert(decode().mode==AgcColorMode::Disabled);
 cx[0x202]=0xcc0010;assert(decode().mode==AgcColorMode::Normal);
 cx[0x202]=0xcc0030;assert(decode().mode==AgcColorMode::Unsupported);
 cx.erase(0x202);assert(decode().mode==AgcColorMode::Legacy);cx[0x202]=0xcc0020;
 cx[0x95]=0x04000780;assert(!decode().full_surface);cx[0x95]=0x04380780;
 cx[0x8e]=0xff;assert(!decode().full_surface);cx[0x8e]=15;
 cx[0x200]=1;assert(!decode().full_surface);cx[0x200]=0;
 cx[0x31b]=1;assert(!decode().simple_surface);cx[0x31b]=0;
 cx.erase(0x81);assert(!decode().full_surface);
 std::array<uint8_t,16> out;out.fill(42);auto sentinel=out;
 assert(!MakeGen5DccClearTexel(Gen5DccKey::One,12,4,0,8,{0,0},out) && out==sentinel);
 assert(!MakeGen5DccClearTexel(Gen5DccKey::ZeroOne,12,7,2,8,{0,0},out));
 assert(MakeGen5DccClearTexel(Gen5DccKey::ZeroOne,12,7,0,8,{0,0},out));
 assert(out[0]==0 && out[6]==0 && out[7]==0x3c);
 assert(MakeGen5DccClearTexel(Gen5DccKey::OneZero,10,0,0,4,{0,0},out));
 assert(out[0]==255 && out[2]==255 && out[3]==0);
 assert(MakeGen5DccClearTexel(Gen5DccKey::Register,12,7,0,8,{0x44332211,0x88776655},out));
 assert(out[0]==0x11 && out[7]==0x88);
 assert(ClassifyUniformGen5Dcc(std::array<uint8_t,2>{0xff,0xff})==Gen5DccKey::Uncompressed);
 assert(ClassifyUniformGen5Dcc(std::array<uint8_t,2>{0,0xff})==Gen5DccKey::Unsupported);
 assert(ClassifyUniformGen5Dcc(std::array<uint8_t,2>{0x60,0x60})==Gen5DccKey::Unsupported);
}
''')

    def test_materialize_before_publication_and_fail_closed(self):
        source=(ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        function=execution.block(source,'bool MaterializeGen5ColorMetadata(')
        header=(ROOT/'src/executor/ps5_desktop/agc_color_metadata.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <cstring>
using namespace Lsx4::Ps5Desktop;
using VulkanGen5ReadBytes=bool(*)(void*,uint64_t,void*,size_t);
using VulkanGen5WriteBytes=bool(*)(void*,uint64_t,const void*,size_t);
using VulkanGen5FillBytes=bool(*)(void*,uint64_t,const void*,size_t,size_t);
constexpr unsigned VK_FORMAT_UNDEFINED=0;
struct Format {unsigned vulkan,element_bytes;};
Format GetGen5RenderTargetFormat(unsigned,unsigned,unsigned){return {1,8};}
size_t Gen5GuestImageStorageBytes(unsigned,unsigned,unsigned,unsigned){return 512;}
struct VulkanGen5GraphicsDraw {AgcColorMetadata color_metadata;
 uint64_t target_address=4096;unsigned vertex_count=3,target_width=8,target_height=8;
 bool indexed=false,native_raster_domain=false;unsigned target_format=12,target_number_type=7,target_channel_order=0,target_tile_mode=27;};
struct Memory {std::array<uint8_t,512> surface{};std::array<uint8_t,2> keys{0x40,0x40};
 std::vector<unsigned> writes;bool reject_surface=false,reject_keys=false;
 unsigned surface_reads=0,fill_calls=0;bool no_fill=false;};
bool Read(void* o,uint64_t a,void* dest,size_t n){auto& m=*static_cast<Memory*>(o);
 if(a==4096&&n==512){++m.surface_reads;std::memcpy(dest,m.surface.data(),n);return true;}
 if(a==8192&&n==2){std::memcpy(dest,m.keys.data(),n);return true;}return false;}
bool Write(void* o,uint64_t a,const void* src,size_t n){auto& m=*static_cast<Memory*>(o);
 if(a==4096&&n==512){m.writes.push_back(1);if(m.reject_surface)return false;std::memcpy(m.surface.data(),src,n);return true;}
 if(a==8192&&n==2){m.writes.push_back(2);assert(m.surface[7]==0x3c);if(m.reject_keys)return false;std::memcpy(m.keys.data(),src,n);return true;}return false;}
// This harness isolates DCC ordering. Actual CMASK executor is tested separately.
bool MaterializeGen5Cmask(const VulkanGen5GraphicsDraw& d,VulkanGen5ReadBytes,VulkanGen5WriteBytes,void*){return !d.color_metadata.cmask;}
bool Fill(void* o,uint64_t a,const void* seed,size_t b,size_t n){auto& m=*static_cast<Memory*>(o);
 ++m.fill_calls;if(m.no_fill||m.reject_surface||a!=4096||n!=512)return false;
 m.writes.push_back(1);return FillGen5ClearTexels(m.surface,{static_cast<const uint8_t*>(seed),b});}
'''+function+r'''
int main(){
 VulkanGen5GraphicsDraw d;d.color_metadata.simple_surface=true;d.color_metadata.full_surface=true;
 d.color_metadata.dcc=true;d.color_metadata.dcc_address=8192;
 Memory m;assert(MaterializeGen5ColorMetadata(d,Read,Write,&m,true));
 assert((m.writes==std::vector<unsigned>{1,2})&&m.keys[0]==255&&m.surface[7]==0x3c);
 m.writes.clear();assert(MaterializeGen5ColorMetadata(d,Read,Write,&m,true)&&m.writes.empty());
 m={};m.reject_surface=true;assert(!MaterializeGen5ColorMetadata(d,Read,Write,&m,true));
 assert((m.writes==std::vector<unsigned>{1})&&m.keys[0]==0x40);
 m={};m.keys={0,255};assert(!MaterializeGen5ColorMetadata(d,Read,Write,&m,true)&&m.writes.empty());
 m={};d.indexed=true;assert(!MaterializeGen5ColorMetadata(d,Read,Write,&m,true)&&m.writes.empty());d.indexed=false;
 d.color_metadata.full_surface=false;assert(!MaterializeGen5ColorMetadata(d,Read,Write,&m,true)&&m.writes.empty());
 assert(MaterializeGen5ColorMetadata(d,Read,Write,&m,false)); // attachment LOAD, not partial metadata draw
 d.color_metadata.cmask=true;m={};assert(!MaterializeGen5ColorMetadata(d,Read,Write,&m,false)&&m.writes.empty());
 d.color_metadata.cmask=false;d.color_metadata.dcc_address=4100;
 assert(!MaterializeGen5ColorMetadata(d,Read,Write,&m,false)&&m.writes.empty());
 d.color_metadata.dcc_address=8192;d.color_metadata.full_surface=true;
 d.native_raster_domain=true;
 Memory baseline;assert(MaterializeGen5ColorMetadata(d,Read,Write,&baseline,true));
 m={};assert(MaterializeGen5ColorMetadata(d,Read,Write,&m,true,Fill));
 assert(m.surface==baseline.surface&&m.keys==baseline.keys&&m.writes==baseline.writes);
 assert(m.surface_reads==0&&m.fill_calls==1&&baseline.surface_reads==1);
 // Unavailable callback keeps the old full read / write sequence.
 m={};m.no_fill=true;assert(MaterializeGen5ColorMetadata(d,Read,Write,&m,true,Fill));
 assert(m.surface==baseline.surface&&m.surface_reads==1&&m.writes==baseline.writes);
 m={};m.reject_surface=true;assert(!MaterializeGen5ColorMetadata(d,Read,Write,&m,true,Fill));
 assert(m.keys[0]==0x40&&m.surface_reads==1&&m.fill_calls==1);
 m={};m.reject_keys=true;assert(!MaterializeGen5ColorMetadata(d,Read,Write,&m,true,Fill));
 assert(m.surface==baseline.surface&&m.keys[0]==0x40);
 m={};m.keys={0,255};assert(!MaterializeGen5ColorMetadata(d,Read,Write,&m,true,Fill));
 assert(m.fill_calls==0&&m.writes.empty());
 d.native_raster_domain=false;m={};
 assert(MaterializeGen5ColorMetadata(d,Read,Write,&m,true,Fill));
 assert(m.fill_calls==0&&m.surface_reads==1);
}
''')

if __name__=='__main__':unittest.main()
