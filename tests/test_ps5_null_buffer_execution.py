"""Null RDNA read is not an arbitrary failed guest read fallback."""
from pathlib import Path
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class NullBufferExecution(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_exact_descriptor_and_access_domain(self):
        header = (ROOT/'src/executor/ps5_desktop/gen5_null_buffer.h').as_posix()
        source = '#include "' + header + '"\n' + r'''
#include <cassert>
using namespace Lsx4::Ps5Desktop;
int main() {
 Gen5BufferBinding b{}; b.descriptor_dword_count=4;b.read=true;b.byte_count=28;
 assert(IsGen5ReadOnlyNullBuffer(b));
 b.written=true;assert(!IsGen5ReadOnlyNullBuffer(b));b.written=false;
 b.atomic=true;assert(!IsGen5ReadOnlyNullBuffer(b));b.atomic=false;
 b.read=false;assert(!IsGen5ReadOnlyNullBuffer(b));b.read=true;
 b.guest_address=4096;assert(!IsGen5ReadOnlyNullBuffer(b));b.guest_address=0;
 for(unsigned i=0;i<8;++i){b.descriptor[i]=1;assert(!IsGen5ReadOnlyNullBuffer(b));b.descriptor[i]=0;}
 for(unsigned i=0;i<=8;++i){b.descriptor_dword_count=i;assert(IsGen5ReadOnlyNullBuffer(b)==(i==4));}
}
'''
        self.execute(source)

    def test_bridge_does_not_read_address_zero_or_skip_real_read(self):
        source = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text()
        block = execution.block(source, '    const auto create_guest_buffers =')
        self.assertIn('IsGen5ReadOnlyNullBuffer(guest)', block)
        self.assertIn('(!null_read && guest.guest_address == 0u)', block)
        self.assertIn('(guest.read || guest.written || guest.atomic) && !null_read &&', block)
        self.assertIn('!read_bytes(', block)
        self.assertIn('guest.byte_count > UINT32_C(0x10000000)', block)
        allocation = execution.block(source[source.index('bool ExecuteVulkanGen5Graphics'):], '    const auto create_buffer =')
        self.assertIn('std::memset(', allocation)


if __name__ == '__main__':
    unittest.main()
