"""Execute production native draw wire decoding and gated HLE constructors."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]

class NativeDirectDraw(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_wire_sizes_addresses_flags_and_atomic_failure(self):
        header = (ROOT/'src/executor/ps5_desktop/agc_direct_draw.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <array>
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main(){
 assert(NativeAgcIndexBytes(0)==2&&NativeAgcIndexBytes(1)==4);
 assert(NativeAgcIndexBytes(2)==1&&NativeAgcIndexBytes(3)==0);
 NativeAgcDirectDraw out;
 std::array<uint32_t,5> offset{0xc0033500,6,4,6,0};
 assert(DecodeNativeAgcDirectDraw(offset,0x100000000ULL,10,1,0,out));
 assert(out.indexed&&out.index_bytes==4&&out.index_base==0x100000000ULL&&out.index_offset==4&&out.count==6);
 // The packet's MAX_SIZE (6) bounds the draw, not a stale INDEX_BUFFER_SIZE.
 assert(DecodeNativeAgcDirectDraw(offset,0x100000000ULL,9,1,0,out));
 offset[1]=0;assert(!DecodeNativeAgcDirectDraw(offset,0x100000000ULL,9,1,0,out));offset[1]=6;
 assert(out.count==6&&out.index_offset==4); // failed packets never partially publish
 assert(!DecodeNativeAgcDirectDraw(offset,UINT64_MAX-3,0,1,0,out));
 assert(!DecodeNativeAgcDirectDraw(offset,0x1001,10,1,0,out));
 for(auto t:{2u,3u,4u})assert(!DecodeNativeAgcDirectDraw(offset,0x1000,10,t,0,out));
 offset[3]=7;assert(!DecodeNativeAgcDirectDraw(offset,0x1000,20,0,0,out));offset[3]=6;
 offset[4]=1;assert(!DecodeNativeAgcDirectDraw(offset,0x1000,20,0,0,out));offset[4]=0x20;
 assert(DecodeNativeAgcDirectDraw(offset,0x1000,20,0,0,out));
 // Base vertex is carried to Vulkan's vertexOffset, not rejected.
 assert(DecodeNativeAgcDirectDraw(offset,0x1000,20,0,1,out)&&out.base_vertex==1);
 std::array<uint32_t,6> direct{0xc0042700,3,0x8000,0x501,3,0};
 assert(DecodeNativeAgcDirectDraw(direct,0,0,0,0,out));
 assert(out.index_base==0x50100008000ULL&&out.index_offset==0&&out.count==3&&out.index_bytes==2);
 direct[3]=0x10000;assert(!DecodeNativeAgcDirectDraw(direct,0,0,0,0,out));
 std::array<uint32_t,3> automatic{0xc0012d00,3,2};
 assert(DecodeNativeAgcDirectDraw(automatic,0,0,3,0,out)&&!out.indexed&&out.count==3);
 assert(!DecodeNativeAgcDirectDraw(automatic,0,0,0,4,out));
 automatic[1]=0;assert(DecodeNativeAgcDirectDraw(automatic,0,0,0,4,out)&&out.count==0);
 automatic[0]|=1;assert(!DecodeNativeAgcDirectDraw(automatic,0,0,0,0,out));
 automatic[0]=0xc0022d00;assert(!DecodeNativeAgcDirectDraw(automatic,0,0,0,0,out));
 automatic[0]=0xc0012d00;automatic[2]=0;assert(!DecodeNativeAgcDirectDraw(automatic,0,0,0,0,out));
 assert(!DecodeNativeAgcDirectDraw({},0,0,0,0,out));
 assert(!IsNativeAgcDirectDraw(0x1c)&&IsNativeAgcDirectDraw(0x2d));
}
''')

    def test_native_constructor_and_legacy_packet_are_separate(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        functions=execution.block(source,'bool TryAgcDcbDrawIndexAuto(')+'\n'+execution.block(source,'bool TryAgcDrawIndexOffset(')
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
namespace Lsx4::Translation{struct HleBridgeRequest{std::array<uint64_t,6> integer_arguments{};};}
bool full=false,writable=true;unsigned reserved=0;
bool UseFullGen5Graphics(){return full;}
constexpr uint32_t AgcItNop=0x10,AgcRDrawIndexAuto=4,AgcItDrawIndexOffset2=0x35;
std::array<uint32_t,7> packet{};
uint32_t AgcPm4(unsigned n,unsigned op,unsigned r){return 0xc0000000u|((n-2)<<16)|(op<<8)|(r<<2);}
bool TryAllocateAgcCommandDwords(uint64_t a,unsigned n,uint64_t& out){reserved=n;out=0x1000;return a!=0;}
bool TryWriteGuestBytes(uint64_t a,const void*p,size_t n){if(!writable||a!=0x1000)return false;packet={};std::memcpy(packet.data(),p,n);return true;}
'''+functions+r'''
int main(){
 Lsx4::Translation::HleBridgeRequest r;uint64_t result;
 r.integer_arguments={1,3,0x40000000,0,0,0};
 assert(TryAgcDcbDrawIndexAuto(r,result)&&result==0x1000&&reserved==7&&packet[0]==0xc0051010);
 r.integer_arguments[2]=0;assert(TryAgcDcbDrawIndexAuto(r,result)&&result==0);
 full=true;
 for(auto m:{0ULL,0x40000000ULL,0x100ULL,0x100000100ULL}){
  r.integer_arguments[2]=m;assert(TryAgcDcbDrawIndexAuto(r,result)&&result==0x1000&&reserved==3);
  assert(packet[0]==0xc0012d00&&packet[1]==3&&packet[2]==(m==0x100?0x22:2));
 }
 r.integer_arguments[2]=0x200000000ULL;assert(TryAgcDcbDrawIndexAuto(r,result)&&result==0);
 r.integer_arguments={1,4,6,0x100,0,0};
 assert(TryAgcDrawIndexOffset(r,result)&&result==0x1000&&reserved==5);
 assert(packet[0]==0xc0033500&&packet[1]==6&&packet[2]==4&&packet[3]==6&&packet[4]==0x20);
 r.integer_arguments[2]=0;assert(TryAgcDrawIndexOffset(r,result)&&packet[1]==1&&packet[3]==0);
 full=false;r.integer_arguments={1,4,6,0x40000000,0,0};
 assert(TryAgcDrawIndexOffset(r,result)&&packet[4]==0x40000000); // original legacy wire contract
 full=true;writable=false;assert(TryAgcDrawIndexOffset(r,result)&&result==0);
}
''')

    def test_real_consumer_is_gated_and_uses_decoded_32bit_indices(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        self.assertIn('const bool native_direct_draw = UseFullGen5Graphics() &&',source)
        self.assertIn('DecodeNativeAgcDirectDraw(',source)
        self.assertIn('native_draw.index_base : index_buffer_address',source)
        self.assertIn('diagnostic.index_offset = native_draw.index_offset',source)
        self.assertIn('NativeAgcIndexBytes(diagnostic.index_size)',source)
        self.assertIn('native_draw.count == 0u || instance_count == 0u',source)

if __name__=='__main__': unittest.main()
