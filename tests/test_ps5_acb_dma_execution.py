"""Execute the production ACB DMA builder with the witnessed 10-argument ABI."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class AcbDmaExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_packet_abi_addresses_flags_and_failure_boundaries(self):
        source = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        function = execution.block(source, 'bool TryAgcAcbDmaData(')
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
namespace Lsx4::Translation { struct HleBridgeRequest {
 std::array<std::uint64_t,6> integer_arguments{}; std::uint64_t guest_stack{};
}; }
constexpr uint32_t AgcItDmaData=0x50;
uint32_t AgcPm4(uint32_t n,uint32_t op,uint32_t reg){return 0xc0000000u|((n-2)<<16)|(op<<8)|(reg<<2);}
std::array<uint64_t,4> stack;
std::array<uint32_t,7> packet;
bool readable=true,allocatable=true,writable=true;unsigned allocations=0,writes=0;
bool TryReadGuestBytes(uint64_t address,void* out,size_t n){
 if(!readable||address!=0x2008||n!=sizeof(stack))return false;
 memcpy(out,stack.data(),n);return true;
}
bool TryAllocateAgcCommandDwords(uint64_t buffer,uint32_t n,uint64_t& out){
 assert(buffer==0x1000&&n==7);++allocations;out=0x3000;return allocatable;
}
bool TryWriteGuestBytes(uint64_t address,const void* data,size_t n){
 assert(address==0x3000&&n==28);++writes;if(!writable)return false;
 memcpy(packet.data(),data,n);return true;
}
''' + function + r'''
int main(){
 using Lsx4::Translation::HleBridgeRequest;
 // Astro passes destination in RCX, source/size on stack. These are not DCB slots.
 HleBridgeRequest r{{0x1000,3,3,0x40469e600ULL,3,2},0x2000};
 stack={0x11a8fc0000ULL,12441600,0,0};uint64_t result=99;
 assert(TryAgcAcbDmaData(r,result)&&result==0x3000);
 assert(packet[0]==0xc0055000u&&packet[1]==0x66304000u);
 assert(packet[2]==0xa8fc0000u&&packet[3]==0x11u);
 assert(packet[4]==0x0469e600u&&packet[5]==4u&&packet[6]==12441600u);
 // Independent PM4 consumer decoding reconstructs the entire high addresses.
 assert((uint64_t(packet[2])|(uint64_t(packet[3])<<32))==stack[0]);
 assert((uint64_t(packet[4])|(uint64_t(packet[5])<<32))==r.integer_arguments[3]);
 assert(((packet[1]>>29)&3)==3&&((packet[1]>>20)&3)==3);
 stack[2]=1;stack[3]=1;assert(TryAgcAcbDmaData(r,result)&&result);
 assert(packet[6]==(12441600u|0xc0000000u));
 // Immediate source remains an immediate, never a host/guest pointer dereference.
 r.integer_arguments[4]=2;stack={0x12345678,4,0,0};
 assert(TryAgcAcbDmaData(r,result)&&result&&((packet[1]>>29)&3)==2);
 assert(packet[2]==0x12345678&&packet[3]==0&&packet[6]==4);
 auto valid=r;auto valid_stack=stack;
 const auto rejected=[&](){auto count=allocations;result=99;
  assert(TryAgcAcbDmaData(r,result)&&result==0&&allocations==count);r=valid;stack=valid_stack;};
 for(auto n:{0u,1u,0x4000000u,0xffffffffu}){stack[1]=n;rejected();}
 for(auto field:{1u,4u}){r.integer_arguments[field]=4;rejected();}
 r.integer_arguments[1]=2;rejected();
 for(auto field:{2u,5u}){r.integer_arguments[field]=4;rejected();}
 for(auto field:{2u,3u}){stack[field]=2;rejected();}
 readable=false;rejected();readable=true;r.guest_stack=UINT64_MAX-7;rejected();
 allocatable=false;assert(TryAgcAcbDmaData(r,result)&&!result);allocatable=true;
 writable=false;assert(TryAgcAcbDmaData(r,result)&&!result);
}
''')
        self.assertIn('if (symbol == "-RnpfpxIhec") {\n        return TryAgcAcbDmaData(request, result);', source)
        registry = (ROOT/'src/executor/ps5_desktop/hle_provider_registry.h').read_text()
        self.assertIn('{"-RnpfpxIhec", Ps5HleProvider::Graphics5}', registry)


if __name__ == '__main__':
    unittest.main()
