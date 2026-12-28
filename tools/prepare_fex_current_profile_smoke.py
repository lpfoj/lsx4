"""Adapt the retained synthetic smoke to the now-required CPU-profile ABI only."""
from pathlib import Path
import hashlib
import json
import subprocess
import argparse

ROOT=Path(__file__).resolve().parents[1]
ADAPTER=Path('C:/Users/Litesav/AppData/Local/Temp/lsx4-sons-scalar-mtrack-r30-20261026/adapter-source')
OUT=Path('C:/Users/Litesav/AppData/Local/Temp/lsx4-play-crash-fixes-20261031/fex')
SDK=Path('C:/Users/Litesav/AppData/Local/Android/Sdk')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--resolved-balanced',action='store_true')
    args=parser.parse_args()
    original=ADAPTER/'tests/runtime_smoke.cpp'
    source=original.read_text()
    old='  Lsx4FexConfigureRequestV3 configure{'
    assert source.count(old)==1
    source=source.replace('#include "fex_backend_abi_v3.h"','#include "fex_backend_abi_v3.h"\n#include "cpu_tuning.h"',1)
    source=source.replace(old,'''  const auto profile = Executor::CpuTuning::PresetProfile(Executor::CpuTuning::Preset::Compatibility);
  Lsx4FexCpuTuningV1 tuning{};
  static_assert(sizeof(tuning)==sizeof(profile));
  std::memcpy(&tuning,&profile,sizeof(tuning));
  tuning.struct_size=sizeof(tuning);
  tuning.abi_version=LSX4_FEX_CPU_TUNING_ABI_V1;
  Lsx4FexConfigureRequestV3 configure{''',1)
    field='      .guest_cpu_profile_v6 = &guest_cpu_profile,\n'
    assert source.count(field)==1
    source=source.replace(field,field+'      .cpu_tuning_v1 = &tuning,\n',1)
    if args.resolved_balanced:
        source=source.replace('const auto profile = Executor::CpuTuning::PresetProfile(Executor::CpuTuning::Preset::Compatibility);',
                              'auto profile = Executor::CpuTuning::PresetProfile(Executor::CpuTuning::Preset::Balanced);\n'
                              '  Executor::CpuTuning::ResolveAutomaticRuntimePolicy(profile);')
    label='resolved-balanced' if args.resolved_balanced else 'current-profile'
    target=OUT/('runtime-smoke-'+label+'.cpp')
    target.write_text(source)
    binary=OUT/('lsx4_fex2608_runtime_smoke_'+label.replace('-','_'))
    compiler=SDK/'ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin/clang++.exe'
    subprocess.run([str(compiler),'--target=aarch64-none-linux-android26','-std=c++20','-O2','-UNDEBUG',
                    '-I'+str(ROOT/'src/executor'),'-I'+str(ADAPTER/'src'),str(target),'-ldl','-latomic','-o',str(binary)],check=True)
    (OUT/(label+'-smoke-inputs.json')).write_text(json.dumps(dict(
        originalSourceSha256=hashlib.sha256(original.read_bytes()).hexdigest(),
        generatedSourceSha256=hashlib.sha256(target.read_bytes()).hexdigest(),
        cpuTuningSourceSha256=hashlib.sha256((ROOT/'src/executor/cpu_tuning.h').read_bytes()).hexdigest(),
        originalAssertionsRemoved=False,change='Supply the required production '+label+' CPU profile',
        binarySha256=hashlib.sha256(binary.read_bytes()).hexdigest()),indent=2))


if __name__=='__main__':main()
