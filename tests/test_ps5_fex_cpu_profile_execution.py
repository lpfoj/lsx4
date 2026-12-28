"""The real PS5 FEX ABI description must contain every selected CPU field."""
from pathlib import Path
import re
import unittest
from tests import test_exact_snapshot_retry_execution as execution

ROOT=Path(__file__).resolve().parents[1]
class FexCpuProfile(unittest.TestCase):
    execute=execution.ExactSnapshotRetry.execute
    def test_production_serializer_is_complete_and_non_mutating(self):
        abi=(ROOT/'src/executor/fex_backend_abi_v3.h').read_text()
        fields=re.findall(r'uint32_t (\w+);',abi.split('typedef struct Lsx4FexCpuTuningV1 {',1)[1].split('}',1)[0])
        mapped=[n for n in fields if n not in ('struct_size','abi_version','reserved0')]
        header=(ROOT/'src/executor/ps5_desktop/fex_cpu_profile.h').read_text()


        for include in ('executor/cpu_tuning.h','executor/fex_backend_abi_v3.h'):
            header=header.replace('"'+include+'"','"'+(ROOT/'src'/include).as_posix()+'"')
        checks=''.join(f'assert(a.{n}==static_cast<uint32_t>(p.{n}));' for n in mapped)
        self.execute(header+'\n#include <cassert>\n'+r'''
using namespace Executor::CpuTuning;
int main(){
 for(auto preset:{Preset::Compatibility,Preset::Balanced,Preset::Performance,Preset::Custom}){
  auto p=PresetProfile(preset);ResolveAutomaticRuntimePolicy(p);
  p.guest_clock_percent=137;p.jit_disable_mask=0x124;p.per_game_profile=1;
  const auto original=p;const auto a=Lsx4::Ps5Desktop::Ps5FexCpuTuning(p);
  assert(a.struct_size==176 && a.abi_version==LSX4_FEX_CPU_TUNING_ABI_V1 && a.reserved0==0);
  assert(a.identity!=0 && a.identity==HashProfile(p) && HashProfile(p)==HashProfile(original));
''' + checks + r'''
  auto q=p;q.guest_clock_percent=100;
  assert(Lsx4::Ps5Desktop::Ps5FexCpuTuning(q).identity!=a.identity);
 }
}
''')

if __name__=='__main__':unittest.main()
