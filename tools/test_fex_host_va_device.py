"""Run isolated synthetic FEX contracts on the named Vivo, without app changes."""
import hashlib
import argparse
import json
from pathlib import Path
import subprocess
import time
try:
    from android_game_process_guard import assert_no_game_processes
except ModuleNotFoundError:
    from tools.android_game_process_guard import assert_no_game_processes

SDK=Path('C:/Users/Litesav/AppData/Local/Android/Sdk')
ADB=SDK/'platform-tools/adb.exe'
SERIAL='10AG263F1B001HM'
OLD=Path('C:/Users/Litesav/AppData/Local/Temp/lsx4-store-readiness-20261027/fex2')
OUT=Path('C:/Users/Litesav/AppData/Local/Temp/lsx4-play-crash-fixes-20261031/fex')
REMOTE='/data/local/tmp/lsx4-play-crash-fex-20261031'


def adb(*args,timeout=30):
    result=subprocess.run([str(ADB),'-s',SERIAL,*args],capture_output=True,text=True,timeout=timeout)
    if result.returncode:raise RuntimeError(result.stdout+result.stderr)
    return result.stdout


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--control',action='store_true',help='Run unchanged store FEX in a separate folder')
    parser.add_argument('--resolved-balanced',action='store_true')
    args=parser.parse_args()
    suffix=('/resolved-balanced' if args.resolved_balanced else '')+('/control' if args.control else '')
    remote=REMOTE+suffix
    evidence=OUT/suffix.lstrip('/')
    evidence.mkdir(parents=True,exist_ok=True)
    assert adb('shell','getprop','ro.product.model').strip()=='V2546A'
    processes=adb('shell','ps','-A','-o','NAME')
    assert_no_game_processes(processes)
    manifest=json.loads((OLD/'manifest.json').read_text())
    core=(OLD if args.control else OUT)/'libFEXCore.so'
    files=[core,OLD/'liblsx4_fex2608_context_bridge.so',OLD/'liblsx4_fex_backend_v3.so',
           Path(manifest['runtime_dependencies']['libc++_shared.so']['path'])]
    files += [OLD/'adapter-build'/name for name in ('lsx4_fex2608_runtime_smoke','lsx4_fex2608_staged_jit_smoke','lsx4_typed_hle_abi_smoke')]
    runtime_smoke='lsx4_fex2608_runtime_smoke_'+('resolved_balanced' if args.resolved_balanced else 'current_profile')
    files += [OUT/runtime_smoke]
    adb('shell','mkdir','-p',remote)
    for path in files:
        adb('push',str(path),remote+'/'+path.name)
        expected=hashlib.sha256(path.read_bytes()).hexdigest()
        actual=adb('shell','sha256sum',remote+'/'+path.name).split()[0]
        assert actual==expected,path
    tests=[('lsx4_fex2608_staged_jit_smoke','liblsx4_fex2608_context_bridge.so'),
           (runtime_smoke,'liblsx4_fex_backend_v3.so'),
           ('lsx4_typed_hle_abi_smoke','')]
    results=[]
    for executable,argument in tests:
        adb('shell','chmod','700',remote+'/'+executable)
        command='LD_LIBRARY_PATH='+remote+' timeout 45 '+remote+'/'+executable
        if argument:command+=' '+remote+'/'+argument
        start=time.monotonic()
        result=subprocess.run([str(ADB),'-s',SERIAL,'shell',command],capture_output=True,text=True,timeout=55)
        output=result.stdout+result.stderr
        (evidence/(executable+'-device.log')).write_text(output)
        passed=result.returncode==0 and 'PASS' in output
        results.append(dict(test=executable,passed=passed,exitCode=result.returncode,seconds=time.monotonic()-start))
        print(executable,'PASS' if passed else 'FAIL',result.returncode,flush=True)
    (evidence/'device-verification.json').write_text(json.dumps(dict(serial=SERIAL,model='V2546A',
        control=args.control,coreSha256=hashlib.sha256(core.read_bytes()).hexdigest(),
        tests=results,appInstalled=False,appLibrariesReplaced=False,userSettingsChanged=False,
        realmeOrRedmiPhysicalTest=False,gameplayRegressionTest=False),indent=2))
    assert all(test['passed'] for test in results),'See per-test device logs; no gameplay acceptance'


if __name__=='__main__':main()
