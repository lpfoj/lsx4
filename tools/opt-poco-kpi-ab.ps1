[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Experiment,
                                                                            
    [Parameter(Mandatory = $true)][string[]]$Legs,
    [int]$StatSeconds = 10,
                                                                                           
    [int]$WarmupSeconds = 25,
    [int]$BetweenLegsSeconds = 10,
    [string]$AdbTarget = 'adb-65d16af6-M4anBX._adb-tls-connect._tcp'
)
                                                                                                 
                                                                                                  
                                               
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$pkg = 'app.lsx4.android'
$universe = @('run-enable-ctx-reg-change-notify-ab', 'run-enable-gp-state-cache-ab', 'run-enable-vk-state-dedup-ab', 'run-enable-exact-vk-push-constant-dedup', 'run-enable-gnm-submitdone-no-idle-lock-ab', 'run-enable-stage-bind-reuse-ab', 'run-sm8650-a750-bb-dma-clean-epoch-diag', 'run-enable-dma-clean-epoch-skip-ab', 'run-enable-obtain-buffer-memo-ab', 'run-enable-obtain-buffer-memo-range-ab', 'run-enable-dma-dirty-sweep-ab', 'run-enable-stage-bind-reuse-refresh-ab', 'run-enable-hle-copy-cpu-batch-ab', 'run-enable-tracker-lockfree-query-ab', 'run-enable-hot-page-sticky-ab', 'run-enable-hot-page-hash-memo-ab', 'run-enable-hot-page-no-track-ab', 'run-enable-no-descriptor-track-all-ab', 'run-enable-async-guest-invalidation-ab', 'run-enable-hash-tracked-pages-ab', 'run-disable-guest-inline-time')
function Sh([string]$c) { & adb -s $AdbTarget shell $c }
function RunAs([string]$c) { & adb -s $AdbTarget shell "run-as $pkg $c" }
function ProofSnapshot([string]$dest) {
                                                                                                                
    $token = 'kpi-{0}-{1}' -f $PID, ([Guid]::NewGuid().ToString('N').Substring(0, 12))
    $path = "files/lsx4-home/runtime/proof-metrics/snapshot-$token.json"
    & adb -s $AdbTarget shell am broadcast -n "$pkg/.ProofMetricsReceiver" -a "$pkg.CAPTURE_PROOF_METRICS" --es proof_request_token $token | Out-Null
    $deadline = [DateTime]::UtcNow.AddSeconds(20)
    do { & adb -s $AdbTarget shell run-as $pkg test -s $path; if ($LASTEXITCODE -eq 0) { break }; Start-Sleep -Milliseconds 150 } while ([DateTime]::UtcNow -lt $deadline)
    if ($LASTEXITCODE -eq 0) { & adb -s $AdbTarget exec-out run-as $pkg cat $path > $dest; RunAs "rm -f $path" | Out-Null } else { "snapshot timeout $token" }
}
$Legs = @($Legs | ForEach-Object { $_ -split "," } | Where-Object { $_ -ne "" })
foreach ($leg in $Legs) {
    $name, $mk = $leg -split '=', 2
    $want = @(); if ($mk) { $want = $mk -split ';' | Where-Object { $_ } }
    foreach ($m in $universe) { RunAs "rm -f files/lsx4-home/$m" | Out-Null }
    foreach ($m in $want) { RunAs "touch files/lsx4-home/$m" | Out-Null }
    $present = (RunAs 'ls files/lsx4-home/' | Out-String) -split "`n" | Where-Object { $universe -contains $_.Trim() } | ForEach-Object { $_.Trim() }
    $out = Join-Path $repo "artifacts\opt-poco\$Experiment-$name"
    New-Item -ItemType Directory -Force $out | Out-Null
    "=== leg $name markers=[$($present -join ',')] $(Get-Date -Format 'HH:mm:ss')"
    & adb -s $AdbTarget logcat -c
    try {
        & (Join-Path $repo 'scripts\start-bloodborne-gameplay-poco-f7-pro.ps1') -AdbTarget $AdbTarget -AllowThrottledFunctionalRun -SkipPerformanceCeiling -TimeoutSeconds 150 -ProofSnapshotSeconds 20 *>&1 | Out-File (Join-Path $out 'route.log')
    } catch { "route note: $($_.Exception.Message)" }
    Start-Sleep -Seconds 3
                                                                                                          
    $shot = Get-ChildItem ([IO.Path]::GetTempPath()) -Filter 'lsx4-bloodborne-poco-route-*.png' | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($shot) { Copy-Item $shot.FullName (Join-Path $out 'route.png') -Force }
    $gp = (Sh "pidof ${pkg}:game" | Out-String).Trim()
    if (-not $gp) { "LEG ${name}: no game pid"; continue }
    Start-Sleep -Seconds $WarmupSeconds
    ProofSnapshot (Join-Path $out 'proof-before.json')
    Sh 'cat /sys/devices/system/cpu/cpufreq/policy7/scaling_cur_freq /sys/devices/system/cpu/cpufreq/policy0/scaling_cur_freq; for z in /sys/class/thermal/thermal_zone*; do t=$(cat $z/type); case $t in cpu_therm|quiet_therm) printf "%s=%s " $t $(cat $z/temp);; esac; done; dumpsys battery | grep level' | Out-File (Join-Path $out 'context-before.txt')
    Sh 'dumpsys SurfaceFlinger --timestats -clear' | Out-Null
    RunAs "/system/bin/simpleperf stat --per-thread -p $gp --duration $StatSeconds -e instructions:u,cpu-cycles:u" 2>&1 | Out-File (Join-Path $out 'stat-per-thread.txt') -Encoding utf8
    ProofSnapshot (Join-Path $out 'proof-after.json')
    Sh 'dumpsys SurfaceFlinger --timestats -dump --maxlayers 8' | Out-File (Join-Path $out 'sf-after-stat.txt') -Encoding utf8
                                                                                                 
    & adb -s $AdbTarget exec-out screencap -p > (Join-Path $out 'gameplay.png')
    Sh 'cat /sys/devices/system/cpu/cpufreq/policy7/scaling_cur_freq /sys/devices/system/cpu/cpufreq/policy0/scaling_cur_freq' | Out-File (Join-Path $out 'context-after.txt')
    & adb -s $AdbTarget logcat -d -s LSX4Native:I 2>$null | Where-Object { $_ -match 'GP_CACHE_TELEMETRY|MANAGED_OPTIMIZATION\] option=vulkan_driver_calls|ErrorDeviceLost|EXECUTOR_FEX_signal\] delivery rejected' } | Select-Object -Last 6 | Out-File (Join-Path $out 'events.txt') -Encoding utf8
    Sh "am force-stop --user 0 $pkg" | Out-Null
    Start-Sleep -Seconds $BetweenLegsSeconds
}
foreach ($m in $universe) { RunAs "rm -f files/lsx4-home/$m" | Out-Null }
& python3 (Join-Path $repo 'tools\opt-poco-kpi-summarize.py') $Experiment ($Legs | ForEach-Object { ($_ -split '=')[0] })
