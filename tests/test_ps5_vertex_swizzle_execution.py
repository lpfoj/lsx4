"""Execute presenter vertex swizzle admission on observed Astro/Sarah inputs."""
from pathlib import Path
import re
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT = Path(__file__).resolve().parents[1]


class VertexSwizzle(unittest.TestCase):
    execute = execution.ExactSnapshotRetry.execute

    def test_consumed_lanes_preserve_both_titles(self):
        source = (ROOT/'src/executor/ps5_desktop/vulkan_presenter.cpp').read_text(encoding='utf-8')
        functions = '\n'.join(execution.block(source, name) for name in
            ('std::uint32_t Gen5NaturalVertexSwizzle(', 'bool Gen5VertexSwizzleMatches('))
        formats = sorted(set(re.findall(r'VK_FORMAT_[A-Z0-9_]+', functions))
                         | {'VK_FORMAT_R32G32B32A32_SFLOAT'})
        self.execute('#include <cstdint>\n#include <cassert>\n'
            + 'enum VkFormat {' + ','.join(formats) + '};\n' + functions + r'''
int main() {
 // Actual Astro descriptor 07406370,00180005,00000003,00040fac,
 // semantic1 registers13+2: unused Z/W must not discard every screen pass.
 assert(Gen5VertexSwizzleMatches(VK_FORMAT_R32G32_SFLOAT,0xfac,2));
 // Sarah's explicit X,Y,0,1 remains valid, even when all four lanes are read.
 assert(Gen5VertexSwizzleMatches(VK_FORMAT_R32G32_SFLOAT,0x22c,4));
 for(unsigned unused=0;unused<64;++unused)
   assert(Gen5VertexSwizzleMatches(VK_FORMAT_R32G32_SFLOAT,0x2c|(unused<<6),2));
 for(unsigned n=1;n<=4;++n) {
   assert(Gen5VertexSwizzleMatches(VK_FORMAT_R32G32B32A32_SFLOAT,0xfac,n));
   // Wrong selector in ANY consumed component remains rejected.
   for(unsigned lane=0;lane<n;++lane)
     assert(!Gen5VertexSwizzleMatches(VK_FORMAT_R32G32B32A32_SFLOAT,
        0xfac^(1u<<(lane*3)),n));
 }
 assert(!Gen5VertexSwizzleMatches(VK_FORMAT_R32G32_SFLOAT,0xfac,4));
 assert(!Gen5VertexSwizzleMatches(VK_FORMAT_R32G32_SFLOAT,0x225,2));
 assert(!Gen5VertexSwizzleMatches(VK_FORMAT_R32G32_SFLOAT,0xfac,0));
 assert(!Gen5VertexSwizzleMatches(VK_FORMAT_R32G32_SFLOAT,0xfac,5));
}
''')
        self.assertIn('!Gen5VertexSwizzleMatches(format, fetch.descriptor[3]&0xfffu, fetch.components)',source)
        recompiler = (ROOT/'src/executor/ps5_desktop/gen5_compute_recompiler.cpp').read_text(encoding='utf-8')
        self.assertIn('destination.registers_num = attribute.components;',recompiler)


if __name__ == '__main__':
    unittest.main()
