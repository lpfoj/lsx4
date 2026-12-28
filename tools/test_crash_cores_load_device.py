"""Load both newly built cores in disposable processes, never alter an app."""
from pathlib import Path
import hashlib
import json
import subprocess
try:
    from android_game_process_guard import assert_no_game_processes
except ModuleNotFoundError:
    from tools.android_game_process_guard import assert_no_game_processes

ROOT=Path(__file__).resolve().parents[1]
OUT=Path('C:/Users/Litesav/AppData/Local/Temp/lsx4-play-crash-fixes-20261031/cores-v4')
SDK=Path('C:/Users/Litesav/AppData/Local/Android/Sdk')
REMOTE='/data/local/tmp/lsx4-play-crash-cores-20261031'
SERIAL='10AG263F1B001HM'
UNIT=r'''
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int main(int argc,char**argv){
 if(argc!=4)return 2;
 if(setenv("SHADPS4_USER_DIR",argv[2],1)!=0)return 3;
 void* h=dlopen(argv[1],RTLD_NOW|RTLD_LOCAL);
 if(!h){fprintf(stderr,"DLOPEN_FAIL %s\n",dlerror());return 4;}
 const int ps5=strcmp(argv[3],"ps5")==0;
 typedef const char*(*Text)(void);
 Text abi=(Text)dlsym(h,ps5?"executor_lsx4_ps5_runtime_abi":"executor_lsx4_runtime_abi");
 if(!abi)return 5;
 const char* value=abi();
 if(!value||!strstr(value,ps5?"lsx4-ps5-runtime/":"lsx4-runtime-v"))return 6;
 printf("PASS constructors_and_abi=%s platform=%s\n",value,argv[3]);fflush(stdout);
 // Process-resident runtime: do not run global destructors via dlclose/exit.
 _Exit(0);
}
'''


def main():
    adb=[str(SDK/'platform-tools/adb.exe'),'-s',SERIAL]
    def run(args,**kw):return subprocess.run(args,check=True,capture_output=True,text=True,**kw).stdout
    assert run(adb+['shell','getprop','ro.product.model']).strip()=='V2546A'
    processes=run(adb+['shell','ps','-A','-o','NAME'])
    assert_no_game_processes(processes)
    cpp=OUT/'load-probe.c';cpp.write_text(UNIT);binary=OUT/'load-probe'
    compiler=SDK/'ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin/clang.exe'
    run([str(compiler),'--target=aarch64-none-linux-android26','-march=armv8-a','-O2',str(cpp),'-ldl','-o',str(binary)])
    run(adb+['shell','mkdir','-p',REMOTE+'/ps4-home',REMOTE+'/ps5-home'])
    files=[binary,OUT/'liblsx4_executor_android.so',OUT/'liblsx4_executor_ps5_android.so']
    for path in files:
        run(adb+['push',str(path),REMOTE+'/'+path.name])
        assert run(adb+['shell','sha256sum',REMOTE+'/'+path.name]).split()[0]==hashlib.sha256(path.read_bytes()).hexdigest()
    run(adb+['shell','chmod','700',REMOTE+'/'+binary.name])
    results=[]
    for platform,path in zip(('ps4','ps5'),files[1:]):
        output=run(adb+['shell','timeout','20',REMOTE+'/'+binary.name,REMOTE+'/'+path.name,
                       REMOTE+'/'+platform+'-home',platform],timeout=25)
        (OUT/(platform+'-device-load.log')).write_text(output);print(output,flush=True)
        results.append(dict(platform=platform,coreSha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                            passed='PASS' in output))
    (OUT/'device-load-verification.json').write_text(json.dumps(dict(tests=results,
        appChanged=False,nonLseDeviceTested=False,gameplayAcceptance=False),indent=2))


if __name__=='__main__':main()
