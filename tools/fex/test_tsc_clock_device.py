"""Compare original and corrected FEX on real RDTSC/RDTSCP clock profiles."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from android_game_process_guard import assert_no_game_processes

ROOT=Path(__file__).resolve().parents[2]
OLD=Path('C:/Users/Litesav/AppData/Local/Temp/lsx4-store-readiness-20261027/fex2')
OUT=Path('C:/Users/Litesav/AppData/Local/Temp/lsx4-play-crash-fixes-20261031/fex-tsc')
ADAPTER=Path('C:/Users/Litesav/AppData/Local/Temp/lsx4-sons-scalar-mtrack-r30-20261026/adapter-source')
SDK=Path('C:/Users/Litesav/AppData/Local/Android/Sdk')
SERIAL='10AG263F1B001HM'
REMOTE='/data/local/tmp/lsx4-play-crash-tsc-20261031'


def main():
    adb=[str(SDK/'platform-tools/adb.exe'),'-s',SERIAL]
    def run(args,**kw):return subprocess.run(args,check=True,capture_output=True,text=True,**kw).stdout
    assert run(adb+['shell','getprop','ro.product.model']).strip()=='V2546A'
    processes=run(adb+['shell','ps','-A','-o','NAME'])
    assert_no_game_processes(processes)
    original=ADAPTER/'tests/staged_jit_smoke.cpp'
    source=original.read_text().replace('#include "fex_context_bridge_api.h"',
        '#include "fex_context_bridge_api.h"\n#include "cpu_tuning.h"')
    assert source.count('  std::size_t cursor = 0;')==1
    source=source.replace('  std::size_t cursor = 0;', '''  std::size_t cursor = 0;
  code[cursor++] = 0x0f; code[cursor++] = 0x31; // RDTSC
  code[cursor++] = 0x0f; code[cursor++] = 0x01; code[cursor++] = 0xf9; // RDTSCP''')
    source=source.replace('Require(argc == 2,','Require(argc == 4,')
    marker='  create_request.request_cookie = kRequestCookie;'
    assert source.count(marker)==1
    source=source.replace(marker,marker+'''
  auto cpu_profile = Executor::CpuTuning::PresetProfile(Executor::CpuTuning::Preset::Balanced);
  cpu_profile.guest_clock_percent = std::strtoul(argv[2],nullptr,10);
  const unsigned skip = std::strtoul(argv[3],nullptr,10);
  cpu_profile.cycle_skip = static_cast<Executor::CpuTuning::CycleSkipMode>(skip);
  Executor::CpuTuning::ResolveAutomaticRuntimePolicy(cpu_profile);
  Lsx4FexCpuTuningV1 tuning{};
  static_assert(sizeof(tuning)==sizeof(cpu_profile));
  std::memcpy(&tuning,&cpu_profile,sizeof(tuning));
  create_request.cpu_tuning_v1 = &tuning;
''')
    cpp=OUT/'staged-clock-probe.cpp';cpp.write_text(source)
    binary=OUT/'staged-clock-probe'
    compiler=SDK/'ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin/clang++.exe'
    run([str(compiler),'--target=aarch64-none-linux-android26','-march=armv8-a','-moutline-atomics',
         '-std=c++20','-O2','-UNDEBUG','-I'+str(ROOT/'src/executor'),'-I'+str(ADAPTER/'src'),
         str(cpp),'-ldl','-latomic','-o',str(binary)])
    libcxx=Path(json.loads((OLD/'manifest.json').read_text())['runtime_dependencies']['libc++_shared.so']['path'])
    results=[]
    for label,core in [('control',OLD/'libFEXCore.so'),('candidate',OUT/'libFEXCore.so')]:
        remote=REMOTE+'/'+label
        run(adb+['shell','mkdir','-p',remote])
        for file in (core,OLD/'liblsx4_fex2608_context_bridge.so',libcxx,binary):
            run(adb+['push',str(file),remote+'/'+file.name])
            assert run(adb+['shell','sha256sum',remote+'/'+file.name]).split()[0]==hashlib.sha256(file.read_bytes()).hexdigest()
        run(adb+['shell','chmod','700',remote+'/'+binary.name])
        for percent,skip in [(100,0),(85,0),(25,0),(400,0),(100,1),(100,2),(100,3)]:
            command='LD_LIBRARY_PATH='+remote+' timeout 15 '+remote+'/'+binary.name+' '+remote+'/liblsx4_fex2608_context_bridge.so '+str(percent)+' '+str(skip)
            result=subprocess.run(adb+['shell',command],capture_output=True,text=True,timeout=20)
            output=result.stdout+result.stderr
            (OUT/(label+'-clock-'+str(percent)+'-skip-'+str(skip)+'.log')).write_text(output)
            passed=result.returncode==0 and 'PASS' in output
            results.append(dict(label=label,percent=percent,skip=skip,exitCode=result.returncode,passed=passed))
            print(label,percent,skip,result.returncode,'PASS' if passed else 'FAIL',flush=True)
    receipt=dict(tests=results,sourceSha256=hashlib.sha256(cpp.read_bytes()).hexdigest(),
        baseFixtureSha256=hashlib.sha256(original.read_bytes()).hexdigest(),
        candidateSha256=hashlib.sha256((OUT/'libFEXCore.so').read_bytes()).hexdigest(),
        originalAssertionsRemoved=False,appChanged=False,gameplayAcceptance=False)
    (OUT/'clock-device-verification.json').write_text(json.dumps(receipt,indent=2))
    assert results[0]['passed']
    assert all(not x['passed'] for x in results[1:7]),'Old scaled-clock defect did not reproduce'
    assert all(x['passed'] for x in results[7:]),'Corrected clock failed'


if __name__=='__main__':main()
