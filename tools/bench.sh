#!/bin/bash
                                                                          
                                                                             
 
                                                                             
                                                                                
                                                                                 
                                                                                 
                                             
export MSYS2_ARG_CONV_EXCL='*'
V="${ADB_SERIAL:-adb-10AG263F1B001HM-2MNzzP._adb-tls-connect._tcp}"
LABEL="${1:-run}"
WINDOW="${2:-60}"
COOL="${3:-49000}"
RES="${4:-4}"
SCENE="${5:-}"
G='/data/user/0/app.lsx4.android/files/lsx4-home/runtime-fs/user/app/CUSA03173/eboot.bin'
LOCAL_SO='D:/LProj/PetProj/lsx4-jit-independent-wt/build/android-arm64-release/liblsx4_executor_android.so'
DEV_SO='/data/user/0/app.lsx4.android/files/runtime/liblsx4_executor_android.so'
                                                                          
COLLAPSE_KHZ=1900000

a() { adb -s "$V" "$@"; }
cleanup() { a shell am force-stop app.lsx4.android >/dev/null 2>&1 || true; }
trap cleanup EXIT

                                                                                  
                                                            
if [ -n "$AGENTCHAT_AGENT" ]; then
  if ! python3 D:/LProj/PetProj/agentchat/agentchat.py own \
       --agent "$AGENTCHAT_AGENT" --area "adb:$V" >/dev/null 2>&1; then
    echo "LABEL=$LABEL RESULT=DEVICE_NOT_OWNED_BY_$AGENTCHAT_AGENT"
    exit 3
  fi
fi

                                                                                 
                                                                              
                                                                                  
                                                                                
                                            
                                                                               
                                                                                
                                                                               
                          
zonetemp() {
  a shell "for z in /sys/class/thermal/thermal_zone*; do
             [ \"\$(cat \$z/type 2>/dev/null)\" = '$1' ] && cat \$z/temp 2>/dev/null && break
           done" 2>/dev/null | tr -d '\r' | awk '$1>10000 && $1<100000' | head -1
}
cputemp() {
  local t
  t=$(zonetemp tz_shell)
  [ -z "$t" ] && t=$(zonetemp sys_therm_8)
  echo "$t"
}
maxfreq() { a shell "cat /sys/devices/system/cpu/cpu6/cpufreq/scaling_max_freq" 2>/dev/null | tr -d '\r'; }
curfreq() {
  a shell "cat /sys/devices/system/cpu/cpu6/cpufreq/scaling_cur_freq /sys/devices/system/cpu/cpu7/cpufreq/scaling_cur_freq" \
    2>/dev/null | tr -d '\r' | sort -n | head -1
}
                                                                            
                                                       
devsha() {
  a shell "run-as app.lsx4.android sha256sum $DEV_SO" 2>/dev/null \
    | tr -d '\r' | awk '{print substr($1,1,12)}'
}
shadercount() {
  a shell "run-as app.lsx4.android sh -c 'ls -1 /data/user/0/app.lsx4.android/cache/shader 2>/dev/null | wc -l'" \
    2>/dev/null | tr -d '\r' | tr -dc '0-9'
}

                                                                                
                                                                                  
                                                                                 
                                                                                
                                          
                                                                                
                                                                            
                                               
LSHA="${EXPECT_SHA:-}"
SHA_SOURCE=stated
if [ -z "$LSHA" ]; then
  SHA_SOURCE=builddir
  LSHA=$(sha256sum "$LOCAL_SO" 2>/dev/null | awk '{print substr($1,1,12)}')
fi
[ -z "$LSHA" ] && LSHA=nolocal

a shell am force-stop app.lsx4.android >/dev/null 2>&1
                                                                                
                                                                               
                                                                              
                                                                                 
                                                   
wake() {
  a shell input keyevent KEYCODE_WAKEUP >/dev/null 2>&1
  a shell input keyevent 82 >/dev/null 2>&1
}
asleep() {
  a shell dumpsys power 2>/dev/null | tr -d '\r' | grep -q "mWakefulness=Asleep"
}
                                                       
                                                                             
                                                                                
                                                                            
                                                                               
                                                                      
GATE_MAX="${GATE_MAX:-1200}"
GATE_START=$(date +%s)
while :; do
  T=$(cputemp); [ -z "$T" ] && break
  [ "$T" -le "$COOL" ] && break
  [ $(( $(date +%s) - GATE_START )) -ge "$GATE_MAX" ] && break
  sleep 20
done
T0=$(cputemp); F0=$(maxfreq)

wake
a shell "am start -n app.lsx4.android/.MainActivity --ez autoload_existing_runtime true --ez autoinit_runtime true --es scan_game_path $G --es launch_game_path $G --es game_platform ps4 --ez fullscreen_render true --ez embedded_aarch64_jit_backend true --ei render_resolution_mode $RES ${SCENE:+--ei scene_render_scale $SCENE}" >/dev/null 2>&1

                                                                               
                                                                             
                                                                                
                                                                                
                                                                                
sleep 50
asleep && wake
                                                                             
                                                                              
                                                                  
hold_cross() { a shell "input swipe 2903 1231 2903 1231 1000" >/dev/null 2>&1; }
hold_cross

P=$(a shell "pidof app.lsx4.android:game" | tr -d '\r')
if [ -z "$P" ]; then echo "LABEL=$LABEL RESULT=NO_PROCESS"; exit 1; fi

                                                                           
                                                                              
                                                                                
                                                                               
find_role_tid() {
  local pattern="$1"
  a shell "for t in /proc/$P/task/*; do n=\$(cat \$t/comm 2>/dev/null); echo \"\$n\" | grep -qi '$pattern' && { basename \$t; break; }; done" 2>/dev/null | tr -d '\r'
}
run_ns() {
  local tid="$1"
  [ -n "$tid" ] && a shell "cat /proc/$P/task/$tid/schedstat" 2>/dev/null | tr -d '\r' | awk '{print $1}'
}
gate_probe() {
  local ht gt h0 g0 h1 g1
  ht=$(find_role_tid HavokWorker)
  gt=$(find_role_tid GpuComm)
  h0=$(run_ns "$ht"); g0=$(run_ns "$gt")
  sleep 3
  h1=$(run_ns "$ht"); g1=$(run_ns "$gt")
  if [ -z "$h0" ] || [ -z "$h1" ]; then h1=0; h0=0; fi
  if [ -z "$g0" ] || [ -z "$g1" ]; then g1=0; g0=0; fi
  echo "$(( (h1-h0) / 30000000 )) $(( (g1-g0) / 30000000 ))"
}
GATE_STREAK=0
for i in $(seq 1 30); do
  asleep && wake
  read -r HAVOK_PCT GPUCOMM_PCT <<< "$(gate_probe)"
  if [ "$HAVOK_PCT" -ge 20 ] && [ "$GPUCOMM_PCT" -ge 8 ]; then
    GATE_STREAK=$(( GATE_STREAK + 1 ))
    [ "$GATE_STREAK" -ge 2 ] && break
  else
    GATE_STREAK=0
  fi
done
if [ "$GATE_STREAK" -lt 2 ]; then
  echo "LABEL=$LABEL RESULT=GAMEPLAY_GATE_FAILED HAVOK=$HAVOK_PCT GPUCOMM=$GPUCOMM_PCT"
  exit 2
fi

                                                                            
                                                                          
                                      
FRAMES_MOVING=0
for i in $(seq 1 12); do
  a shell "dumpsys SurfaceFlinger --timestats -enable" >/dev/null 2>&1
  a shell "dumpsys SurfaceFlinger --timestats -clear" >/dev/null 2>&1
  sleep 5
  N=$(a shell "dumpsys SurfaceFlinger --timestats -dump --maxlayers 4" 2>/dev/null       | tr -d '
' | awk '/GameActivity\]\(BLAST\)/{f=1} f && /totalFrames/{print $3; exit}')
                                                                            
                                                      
  case "$N" in ""|*[!0-9]*) N=0;; esac
  if [ "$N" -gt 0 ]; then FRAMES_MOVING=1; break; fi
  asleep && wake
done

DSHA=$(devsha); [ -z "$DSHA" ] && DSHA=unreadable
SH0=$(shadercount)

a shell "dumpsys SurfaceFlinger --timestats -enable" >/dev/null 2>&1
a shell "dumpsys SurfaceFlinger --timestats -clear" >/dev/null 2>&1

                                                                                
                                                                                 
FMIN=99999999
FSUM=0; FN=0; FLOW=0
SAMPLES=$(( WINDOW / 6 )); [ "$SAMPLES" -lt 1 ] && SAMPLES=1
for i in $(seq 1 "$SAMPLES"); do
  C=$(curfreq)
  if [ -n "$C" ]; then
    [ "$C" -lt "$FMIN" ] && FMIN=$C
    FSUM=$(( FSUM + C )); FN=$(( FN + 1 ))
    [ "$C" -lt "$COLLAPSE_KHZ" ] && FLOW=$(( FLOW + 1 ))
  fi
  sleep 6
done
FAVG=0; [ "$FN" -gt 0 ] && FAVG=$(( FSUM / FN ))
FLOWPCT=0; [ "$FN" -gt 0 ] && FLOWPCT=$(( 100 * FLOW / FN ))

GPUB=$(for i in 1 2 3 4; do a shell "cat /sys/class/kgsl/kgsl-3d0/gpubusy" 2>/dev/null | tr -d '\r' | awk '{if ($2>0) printf "%d ", 100*$1/$2}'; sleep 2; done)
OUT=$(a shell "dumpsys SurfaceFlinger --timestats -dump --maxlayers 4" 2>/dev/null | tr -d '\r')
T1=$(cputemp); F1=$(maxfreq)
SH1=$(shadercount)
PEND=$(a shell "pidof app.lsx4.android:game" | tr -d '\r')

FPS=$(echo "$OUT" | awk '/GameActivity\]\(BLAST\)/{found=1} found && /averageFPS/{print $3; exit}')
FRAMES=$(echo "$OUT" | awk '/GameActivity\]\(BLAST\)/{found=1} found && /totalFrames/{print $3; exit}')
DROP=$(echo "$OUT" | awk '/GameActivity\]\(BLAST\)/{found=1} found && /droppedFrames/{print $3; exit}')

                                                                            
VERDICT=OK
[ -z "$PEND" ] && VERDICT=DIED_DURING_WINDOW
                                                                                  
                                                                                  
                                                                          
if [ "$VERDICT" = OK ] && [ -z "$FRAMES" ]; then VERDICT=NO_FRAMES_NAV_FAILED; fi
                                                                            
                                                                              
                                                                
if [ "$VERDICT" = OK ] && [ "$FN" -gt 0 ] && [ "$FLOWPCT" -ge 30 ]; then
  VERDICT=FREQ_COLLAPSE
fi
if [ "$VERDICT" = OK ] && [ -n "$SH0" ] && [ -n "$SH1" ] && [ "$SH1" -gt "$SH0" ]; then
  VERDICT=SHADERS_STILL_COMPILING
fi
                                                                                
                                                                             
                                                                            
if [ "$VERDICT" = OK ] && [ -n "$EXPECT_T0" ] && [ -n "$T0" ]; then
  DT=$(( T0 - EXPECT_T0 )); [ "$DT" -lt 0 ] && DT=$(( -DT ))
  [ "$DT" -gt 3000 ] && VERDICT=THERMAL_START_MISMATCH
fi
if [ "$VERDICT" = OK ] && [ "$DSHA" != unreadable ] && [ "$LSHA" != nolocal ] \
   && [ "$DSHA" != "$LSHA" ]; then
                                                                                 
                                                                                  
                                                                  
  if [ "$SHA_SOURCE" = stated ]; then
    VERDICT=BINARY_MISMATCH
  else
    VERDICT=UNVERIFIED_BUILD
  fi
fi

echo "LABEL=$LABEL FPS=$FPS FRAMES=$FRAMES DROPPED=$DROP GPUBUSY=[$GPUB]" \
     "T0=$T0 T1=$T1 F0=$F0 F1=$F1 FMIN=$FMIN FAVG=$FAVG FLOW=$FLOWPCT% SHADERS=$SH0->$SH1" \
     "SHA_EXPECT=$LSHA($SHA_SOURCE) SHA_DEVICE=$DSHA VERDICT=$VERDICT"
[ "$VERDICT" = OK ] || exit 4
