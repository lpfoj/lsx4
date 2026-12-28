"""Execute named-map SysV argument validation and real mapping delegation."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class Ps5NamedDirectMemory(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_name_stack_boundaries_and_mapping_errors(self):
        runtime = (ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text(encoding='utf-8')
        function = execution.block(runtime, 'bool TryMapNamedDirectMemory(')
        self.execute(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <cstring>
#include <limits>
#include <string>
namespace Lsx4::Translation { struct HleBridgeRequest {
 std::array<uint64_t,6> integer_arguments{}; uint64_t guest_stack{};
}; }
uint64_t OrbisError(uint32_t e){ return uint64_t(int64_t(int32_t(e))); }
uint64_t name_address=0x2000, mapping_result=0;
std::string name="ASTRO pool", recorded;
bool stack_ok=true, read_ok=true; unsigned calls=0, reads=0;
bool TryReadGuestValue(uint64_t address,uint64_t& out){
 if(!stack_ok||address!=0x1008)return false;out=name_address;return true;
}
bool TryReadGuestBytes(uint64_t address,void* out,size_t size){
 ++reads;
 if(!read_ok||size!=1||address<name_address||address-name_address>name.size())return false;
 *static_cast<char*>(out)=name.c_str()[address-name_address];return true;
}
bool TryMapDirectMemory(const Lsx4::Translation::HleBridgeRequest& r,uint64_t& result,const char* label){
 ++calls;recorded=label;assert(r.integer_arguments[0]==0x3000);
 result=mapping_result;return true;
}
''' + function + r'''
int main(){
 Lsx4::Translation::HleBridgeRequest r;r.guest_stack=0x1000;r.integer_arguments[0]=0x3000;
 uint64_t result=99;
 assert(TryMapNamedDirectMemory(r,result)&&result==0&&calls==1&&recorded==name);
 mapping_result=OrbisError(0x8002000c);
 assert(TryMapNamedDirectMemory(r,result)&&result==mapping_result&&calls==2);
 name=std::string(31,'x');mapping_result=0;
 assert(TryMapNamedDirectMemory(r,result)&&result==0&&calls==3&&recorded==name);
 name="";assert(TryMapNamedDirectMemory(r,result)&&result==0&&calls==4);
 name=std::string(32,'x');
 assert(TryMapNamedDirectMemory(r,result)&&result==OrbisError(0x8002003f)&&calls==4);
 read_ok=false;assert(TryMapNamedDirectMemory(r,result)&&result==OrbisError(0x80020101)&&calls==4);
 read_ok=true;stack_ok=false;
 assert(TryMapNamedDirectMemory(r,result)&&result==OrbisError(0x80020101)&&calls==4);
 stack_ok=true;name_address=0;
 assert(TryMapNamedDirectMemory(r,result)&&result==OrbisError(0x80020101)&&calls==4);
 name_address=UINT64_MAX;name="abc";
 assert(TryMapNamedDirectMemory(r,result)&&result==OrbisError(0x80020101)&&calls==4);
 r.guest_stack=UINT64_MAX-7;auto before=reads;
 assert(TryMapNamedDirectMemory(r,result)&&result==OrbisError(0x80020101)&&calls==4&&reads==before);
}
''')


if __name__ == '__main__':
    unittest.main()
