"""Native direct register selector normalization and atomic publication."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution
ROOT = Path(__file__).resolve().parents[1]

class DirectRegisters(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_selectors_bounds_and_failed_tail(self):
        header = (ROOT/'src/executor/ps5_desktop/agc_indirect_packet.h').as_posix()
        self.execute('#include "'+header+'"\n'+r'''
#include <cassert>
#include <cstring>
#include <unordered_map>
using namespace Lsx4::Ps5Desktop;
int main(){
 std::array<uint32_t,3> payload{0,0xcc0010,42}; bool readable=true;
 auto read=[&](uint64_t p,void* out,size_t n){if(!readable||p!=4100||n!=12)return false;memcpy(out,payload.data(),n);return true;};
 for(unsigned bits=0;bits<8;++bits){
  std::unordered_map<uint32_t,uint32_t> regs{{0x202,0xcc0000}};
  payload[0]=0x202u|(bits<<28);
  assert(ApplyNativeAgcDirectRegisters(4096,4,read,regs));
  assert(regs.size()==2&&regs.at(0x202)==0xcc0010&&regs.at(0x203)==42);
 }
 for(uint32_t start:std::array{0xffffffffu,0x80000202u,0x10000u,0xffffu}){
  std::unordered_map<uint32_t,uint32_t> regs{{0x202,7}};auto old=regs;payload[0]=start;
  assert(!ApplyNativeAgcDirectRegisters(4096,4,read,regs)&&regs==old);
 }
 std::unordered_map<uint32_t,uint32_t> regs{{0x202,7}};auto old=regs;payload[0]=0x202;
 readable=false;assert(!ApplyNativeAgcDirectRegisters(4096,4,read,regs)&&regs==old);
 assert(!ApplyNativeAgcDirectRegisters(UINT64_MAX-4,4,read,regs));
 assert(!ApplyNativeAgcDirectRegisters(4096,2,read,regs));
}
''')

    def test_actual_runtime_keeps_legacy_route(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        self.assertIn('if (UseFullGen5Graphics() && !Lsx4::Ps5Desktop::ApplyNativeAgcDirectRegisters(',source)
        self.assertIn('!UseFullGen5Graphics() && index < length - 2u',source)
        self.assertIn('(*destination)[start_register + index] = value;',source)

    def test_state_trace_is_opt_in_bounded_and_read_only(self):
        source=(ROOT/'src/executor/ps5_desktop/runtime_api.cpp').read_text()
        trace=source.split('void TraceNativeAgcState(',1)[1].split('// A gameplay frame',1)[0]
        self.assertIn('if (!UseFullGen5Graphics()) return;',trace)
        self.assertIn('diag-ps5-agc-state-trace',trace)
        self.assertIn('if (!enabled) return;',trace)
        self.assertIn('if (count >= 256u) return;',trace)
        self.assertIn('const std::unordered_map',trace)
        self.assertIn('cx.find(reg)',trace)
        self.assertNotIn('cx[',trace)
        self.assertNotIn('TryWriteGuest',trace)
        self.assertNotIn('TryReadGuest',trace)
        self.assertIn('raw_pair=%08x:%08x',trace)
        self.assertIn('std::span<const std::array',trace)
        self.assertIn('TraceNativeAgcState(packet_address, header, cx_registers, entries, packet);',source)
        self.assertIn('ps5-agc-state-%d.log',trace)

if __name__=='__main__': unittest.main()
