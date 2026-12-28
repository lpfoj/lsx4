"""Execute own PS5 FEX handshake selection, including strict negative controls."""
from pathlib import Path
import unittest
from unittest import mock
from tests import test_exact_snapshot_retry_execution as support

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src/executor/ps5_desktop'


class Ps5FexGeometryPolicy(unittest.TestCase):
    def execute(self, source):
        command, env, msvc = support.compiler_command()
        include = ['/I' + str(ROOT / 'src')] if msvc else ['-I', str(ROOT / 'src')]
        with mock.patch.object(support, 'compiler_command', return_value=(command + include, env, msvc)):
            support.ExactSnapshotRetry.execute(self, source)

    def test_geometry_uses_existing_flags_without_weakening_memory_or_title_gates(self):
        self.execute('#define LSX4_PS5_DESKTOP_PATH 1\n#include "' +
                     (SRC / 'gen5_fex_geometry_policy.h').as_posix() + '"\n' + r'''
#include <cassert>
int main(){
 using Lsx4::Ps5Desktop::Gen5FexGeometryFlags;
 for(auto title:{"","LOCAL","PPSA28997","PPSA289970","PPSA2899","PPSA21564","CUSA00004"})
  for(bool selected:{false,true})
   for(unsigned linking=0;linking<4;++linking)
    for(unsigned size=0;size<5;++size){
     auto flags=Gen5FexGeometryFlags(title,selected,linking,size);
     if(title!="PPSA28997"||!selected||linking!=1||size>2)assert(flags==0);
     else{
      assert(flags&LSX4_FEX_CONFIG_EXACT_MULTIBLOCK_AB);
      assert(bool(flags&LSX4_FEX_CONFIG_MAXINST_256_AB)==(size==0));
      assert(bool(flags&LSX4_FEX_CONFIG_MAXINST_512_AB)==(size==1));
     }
     assert(!(flags&(LSX4_FEX_CONFIG_RELAX_VECTOR_TSO_AB|LSX4_FEX_CONFIG_RELAX_MEMCPY_SET_TSO_AB)));
    }
 assert(Gen5FexGeometryFlags("PPSA28997",true,1,0xffffffffu)==0);
}
''')

    def test_ps5_preflight_retains_profile_load_and_existing_loader_contract(self):
        source = (SRC / 'runtime_api.cpp').read_text()
        at = source.index('const auto geometry_marker =')
        body = source[at:source.index('const auto trial_marker =', at)]
        self.assertIn('Gen5FexSonsProfile(root)', body)
        self.assertIn('!Ps5MarkerAppliesToTitle(geometry_marker.c_str(), {})', body)
        self.assertIn('Ps5MarkerAppliesToTitle(geometry_marker.c_str(), "PPSA28997")', body)
        self.assertIn('preflight.cpu_tuning.block_linking, preflight.cpu_tuning.jit_block_size', body)
        self.assertIn('preflight.configure_flags |= geometry_flags', body)
        self.assertNotIn('required_capabilities', body)
        self.assertNotIn('setenv', body)
        self.assertNotIn('CONFIG_SMCCHECKS', body)

    def test_new_policy_has_no_ps4_preprocessed_tokens(self):
        from tests.test_ps5_gpu_content_ps4_isolation_execution import GpuContentPs4Isolation
        self.assertEqual(GpuContentPs4Isolation().preprocess(
            (SRC / 'gen5_fex_geometry_policy.h').read_text()), [])


if __name__ == '__main__':
    unittest.main()
