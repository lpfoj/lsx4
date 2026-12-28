"""Reproduce parked-logger deadlock and run production logging wrappers on Vivo."""
from pathlib import Path
import hashlib
import json
import subprocess
try:
    from android_game_process_guard import assert_no_game_processes
except ModuleNotFoundError:
    from tools.android_game_process_guard import assert_no_game_processes

ROOT=Path(__file__).resolve().parents[1]
OUT=Path('C:/Users/Litesav/AppData/Local/Temp/lsx4-play-crash-fixes-20261031/pause-log')
SDK=Path('C:/Users/Litesav/AppData/Local/Android/Sdk')
SERIAL='10AG263F1B001HM'
REMOTE='/data/local/tmp/lsx4-play-crash-pause-log-20261031'

UNIT=r'''
#include <android/log.h>
#include <atomic>
#include <cassert>
#include <cerrno>
#include <chrono>
#include <cstdio>
#include <future>
#include <mutex>
#include <pthread.h>
#include <signal.h>
#include <thread>
#include <unistd.h>
#include "android_pause_signal_guard.h"
std::mutex logger;
std::atomic<bool> pause_active{},parked{},inside{},leave_call{},pending{};
thread_local bool guest{};
void Handler(int){
 if(!pause_active.load())return;
 parked=true;sigset_t set;sigemptyset(&set);sigaddset(&set,SIGVTALRM);int sig;
 do{sigwait(&set,&sig);}while(pause_active.load());
 parked=false;
}
int Log(int result){
 std::lock_guard lock(logger);
 if(guest){inside=true;while(!leave_call.load()){
  sigset_t set;sigpending(&set);pending=sigismember(&set,SIGVTALRM)==1;usleep(1000);
 }}
 errno=EIO;return result;
}
extern "C" int __real___android_log_vprint(int,const char*,const char*,va_list){return Log(37);}
extern "C" int __real___android_log_buf_vprint(int,int,const char*,const char*,va_list){return Log(41);}
extern "C" int __real___android_log_write(int,const char*,const char*){return Log(43);}
extern "C" int __real___android_log_buf_write(int,int,const char*,const char*){return Log(47);}
extern "C" int __wrap___android_log_print(int,const char*,const char*,...);
extern "C" int __wrap___android_log_vprint(int,const char*,const char*,va_list);
extern "C" int __wrap___android_log_buf_print(int,int,const char*,const char*,...);
extern "C" int __wrap___android_log_buf_vprint(int,int,const char*,const char*,va_list);
extern "C" int __wrap___android_log_write(int,const char*,const char*);
extern "C" int __wrap___android_log_buf_write(int,int,const char*,const char*);
template<class P>void Until(P p){
 auto end=std::chrono::steady_clock::now()+std::chrono::seconds(3);
 while(!p()){assert(std::chrono::steady_clock::now()<end);usleep(1000);}
}
int Varargs(bool buffer,const char* format,...){
 va_list args;va_start(args,format);
 int r=buffer?__wrap___android_log_buf_vprint(0,4,"test",format,args)
             :__wrap___android_log_vprint(4,"test",format,args);
 va_end(args);return r;
}
void Case(bool guarded){
 inside=false;leave_call=false;pending=false;parked=false;pause_active=true;
 std::thread g([&]{guest=true;int r=guarded?__wrap___android_log_print(4,"test","%d",19):Log(37);
  assert(r==37&&errno==EIO);});
 Until([]{return inside.load();});assert(pthread_kill(g.native_handle(),SIGVTALRM)==0);
 Until([]{return parked.load()||pending.load();});
 auto ui=std::async(std::launch::async,[]{return __wrap___android_log_write(4,"ui","pause");});
 leave_call=true;
 bool responsive=ui.wait_for(std::chrono::milliseconds(150))==std::future_status::ready;
 assert(responsive==guarded);
 Until([]{return parked.load();});pause_active=false;
 assert(pthread_kill(g.native_handle(),SIGVTALRM)==0);g.join();assert(ui.get()==43);
}
int main(){
 static_assert(std::atomic<bool>::is_always_lock_free);
 struct sigaction action{};action.sa_handler=&Handler;sigemptyset(&action.sa_mask);
 assert(sigaction(SIGVTALRM,&action,nullptr)==0);
 Case(false);for(int i=0;i<20;++i)Case(true);
 sigset_t before,after,extra;sigemptyset(&extra);sigaddset(&extra,SIGUSR1);
 pthread_sigmask(SIG_BLOCK,&extra,nullptr);pthread_sigmask(SIG_SETMASK,nullptr,&before);
 errno=ERANGE;{
  Executor::AndroidPauseSignalGuard outer;Executor::AndroidPauseSignalGuard inner;
  pthread_sigmask(SIG_SETMASK,nullptr,&after);
  assert(sigismember(&after,SIGVTALRM)==1&&sigismember(&after,SIGUSR1)==1);
  assert(errno==ERANGE);
 }
 pthread_sigmask(SIG_SETMASK,nullptr,&after);assert(errno==ERANGE);
 for(int sig=1;sig<NSIG;++sig)assert(sigismember(&before,sig)==sigismember(&after,sig));
 assert(Varargs(false,"%d",17)==37);assert(Varargs(true,"%d",17)==41);
 assert(__wrap___android_log_buf_print(0,4,"test","%d",17)==41);
 assert(__wrap___android_log_buf_write(0,4,"test","text")==47);
 puts("PASS old_deadlock_reproduced=1 guarded_pause_resume=20 mask_preserved=1 errno_preserved=1 wrappers=6");
}
'''


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    adb=[str(SDK/'platform-tools/adb.exe'),'-s',SERIAL]
    def run(args,**kw):return subprocess.run(args,check=True,capture_output=True,text=True,**kw).stdout
    assert run(adb+['shell','getprop','ro.product.model']).strip()=='V2546A'
    processes=run(adb+['shell','ps','-A','-o','NAME'])
    assert_no_game_processes(processes)
    cpp=OUT/'probe.cpp';cpp.write_text(UNIT)
    binary=OUT/'pause-log-probe'
    compiler=SDK/'ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin/clang++.exe'
    production=ROOT/'src/executor/android_pause_safe_log.cpp'
    run([str(compiler),'--target=aarch64-none-linux-android26','-march=armv8-a','-moutline-atomics',
         '-std=c++20','-O2','-UNDEBUG','-static-libstdc++','-I'+str(ROOT/'src/executor'),
         '-I'+str(ROOT/'funnel-arm/src'),str(cpp),str(production),'-o',str(binary)])
    run(adb+['shell','mkdir','-p',REMOTE]);run(adb+['push',str(binary),REMOTE+'/probe'])
    digest=hashlib.sha256(binary.read_bytes()).hexdigest()
    assert run(adb+['shell','sha256sum',REMOTE+'/probe']).split()[0]==digest
    run(adb+['shell','chmod','700',REMOTE+'/probe'])
    result=run(adb+['shell','timeout','20',REMOTE+'/probe'],timeout=25)
    (OUT/'device.log').write_text(result);print(result)
    (OUT/'verification.json').write_text(json.dumps(dict(
        sourceSha256=hashlib.sha256(production.read_bytes()).hexdigest(),
        headerSha256=hashlib.sha256((ROOT/'src/executor/android_pause_signal_guard.h').read_bytes()).hexdigest(),
        binarySha256=digest,serial=SERIAL,passed='PASS' in result,
        appChanged=False,gameplayAcceptance=False),indent=2))


if __name__=='__main__':main()
