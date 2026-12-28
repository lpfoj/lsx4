[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Series,
    [int]$StatSeconds = 12,
    [int]$RecordSeconds = 12,
    [switch]$CallGraph,
    [switch]$CallGraphDwarf,
    [switch]$OffCpu,
                                                                     
    [string[]]$Markers = @(),
    [string]$AdbTarget = 'adb-65d16af6-M4anBX._adb-tls-connect._tcp'
)
                                                                                              
                                                                                              
                                                                                   
                                                                                      
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$pkg = 'app.lsx4.android'
$out = Join-Path $repo "artifacts\opt-poco\$Series"
New-Item -ItemType Directory -Force $out | Out-Null
function Sh([string]$cmd) { & adb -s $AdbTarget shell $cmd }
function RunAs([string]$cmd) { & adb -s $AdbTarget shell "run-as $pkg $cmd" }
"$Series profile: stat=$StatSeconds s record=$RecordSeconds s"
$Markers = @($Markers | ForEach-Object { $_ -split ',' } | Where-Object { $_ -ne '' })
foreach ($m in $Markers) { RunAs "touch files/lsx4-home/$m" | Out-Null }
& adb -s $AdbTarget logcat -c
                                                                                     
try {
    & (Join-Path $repo 'scripts\start-bloodborne-gameplay-poco-f7-pro.ps1') -AdbTarget $AdbTarget -AllowThrottledFunctionalRun -SkipPerformanceCeiling -TimeoutSeconds 150 -ProofSnapshotSeconds 20 *>&1 | Out-File (Join-Path $out 'route.log')
} catch { "route note: $($_.Exception.Message)" }
Start-Sleep -Seconds 3
$gp = (Sh "pidof ${pkg}:game" | Out-String).Trim()
if (-not $gp) { foreach ($m in $Markers) { RunAs "rm -f files/lsx4-home/$m" | Out-Null }; "NO GAME PID - route failed"; exit 2 }
"game pid $gp"
Sh 'cat /sys/devices/system/cpu/cpufreq/policy7/scaling_cur_freq /sys/devices/system/cpu/cpufreq/policy0/scaling_cur_freq' | Out-File (Join-Path $out 'clocks-before-stat.txt')
Sh 'dumpsys SurfaceFlinger --timestats -clear' | Out-Null
                                                                                                  
RunAs "/system/bin/simpleperf stat --per-thread -p $gp --duration $StatSeconds -e instructions:u,cpu-cycles:u,task-clock" 2>&1 | Out-File (Join-Path $out 'stat-per-thread.txt') -Encoding utf8
Sh 'dumpsys SurfaceFlinger --timestats -dump --maxlayers 8' | Out-File (Join-Path $out 'sf-after-stat.txt') -Encoding utf8
Sh 'cat /sys/devices/system/cpu/cpufreq/policy7/scaling_cur_freq /sys/devices/system/cpu/cpufreq/policy0/scaling_cur_freq' | Out-File (Join-Path $out 'clocks-after-stat.txt')
                                                                                               
$cg = if ($CallGraphDwarf) { '--call-graph dwarf' } elseif ($CallGraph) { '--call-graph fp' } else { '' }
$freq = if ($CallGraphDwarf) { 400 } else { 2000 }
                                                                              
$offcpu_flag = if ($OffCpu) { '--trace-offcpu' } else { '' }
RunAs "/system/bin/simpleperf record -p $gp --duration $RecordSeconds -e cpu-clock:u -f $freq $cg $offcpu_flag -o files/opt-perf.data" 2>&1 | Out-File (Join-Path $out 'record.log') -Encoding utf8
$map = "/data/local/tmp/perf-$gp.map"
$hasMap = ((Sh "ls $map 2>/dev/null" | Out-String).Trim() -ne '')
"perf-map present: $hasMap"
if ($hasMap) { & adb -s $AdbTarget pull $map (Join-Path $out "perf-$gp.map") | Out-Null }
RunAs "/system/bin/simpleperf report -i files/opt-perf.data --sort comm -n --percent-limit 0.5" 2>&1 | Out-File (Join-Path $out 'report-by-thread.txt') -Encoding utf8
RunAs "/system/bin/simpleperf report -i files/opt-perf.data --sort comm,dso -n --percent-limit 0.3" 2>&1 | Out-File (Join-Path $out 'report-by-thread-dso.txt') -Encoding utf8
RunAs "/system/bin/simpleperf report -i files/opt-perf.data --sort dso,symbol -n --percent-limit 0.4" 2>&1 | Out-File (Join-Path $out 'report-by-symbol.txt') -Encoding utf8
if ($OffCpu) {
                                                                                    
    RunAs "/system/bin/simpleperf report -i files/opt-perf.data --comms Game:Main --sort symbol -n -g caller --percent-limit 1.0" 2>&1 | Out-File (Join-Path $out 'offcpu-gamemain-callers.txt') -Encoding utf8
}
Sh "am force-stop --user 0 $pkg" | Out-Null
foreach ($m in $Markers) { RunAs "rm -f files/lsx4-home/$m" | Out-Null }
                                                                                               
& adb -s $AdbTarget exec-out "run-as $pkg cat files/opt-perf.data" > (Join-Path $out 'perf.data')
RunAs "rm -f files/opt-perf.data" | Out-Null
"profile captured -> $out"
