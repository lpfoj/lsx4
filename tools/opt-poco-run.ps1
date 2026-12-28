[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Series,
    [int]$Windows = 3,
    [int]$MeasureSeconds = 12,
    [int]$GapSeconds = 20,
    [string]$AdbTarget = 'adb-65d16af6-M4anBX._adb-tls-connect._tcp',
    [switch]$SkipPreflight,
    [switch]$AllowThrottled
)
                                                                                                   
                                                                                                  
                                                                                           
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$out = Join-Path $repo "artifacts\opt-poco\$Series"
New-Item -ItemType Directory -Force $out | Out-Null
$log = Join-Path $out 'run.log'
function Log([string]$m) { $line = "{0} {1}" -f (Get-Date -Format 'HH:mm:ss'), $m; $line | Tee-Object -FilePath $log -Append }
function Threads([string]$tag) {
                                                                                                  
    $gamePid = (& adb -s $AdbTarget shell pidof app.lsx4.android:game 2>$null | Out-String).Trim()
    if (-not $gamePid) { Log "[threads:$tag] no game pid"; return }
    $script = 'for t in /proc/' + $gamePid + '/task/*; do c=$(cat $t/comm 2>/dev/null); s=$(sed "s/.*) //" $t/stat 2>/dev/null); set -- $s; echo "$(basename $t)|$c|${12}|${13}"; done; echo "clock|$(getconf CLK_TCK)|$(cat /proc/uptime)"'
    & adb -s $AdbTarget shell $script | Out-File (Join-Path $out "threads-$tag.txt") -Encoding utf8
    Log "[threads:$tag] pid=$gamePid captured"
}
function Thermal([string]$tag) {
    $script = 'cat /sys/devices/system/cpu/cpufreq/policy0/scaling_cur_freq /sys/devices/system/cpu/cpufreq/policy7/scaling_cur_freq /sys/devices/system/cpu/cpufreq/policy7/scaling_max_freq 2>/dev/null | tr "\n" " "; for z in /sys/class/thermal/thermal_zone*; do t=$(cat $z/type); case $t in quiet_therm|cpu_therm|cpuss-0|cpuss-1) printf "%s=%s " $t $(cat $z/temp);; esac; done; dumpsys battery | grep temperature | tr -d "\n"'
    $raw = & adb -s $AdbTarget shell $script
    Log "[thermal:$tag] $($raw -join ' ')"
}
Log "=== series $Series start; windows=$Windows measure=$MeasureSeconds s gap=$GapSeconds s"
Thermal 'before-preflight'
if (-not $SkipPreflight) {
    try {
        & (Join-Path $repo 'scripts\preflight-poco-f7-pro-performance-test.ps1') -AdbTarget $AdbTarget 2>&1 | Tee-Object -FilePath (Join-Path $out 'preflight.log') | Out-Null
        Log "preflight: PASS"
    } catch {
        Log "preflight: FAIL ($($_.Exception.Message -replace '\s+',' '))"
        if (-not $AllowThrottled) { throw }
    }
}
Thermal 'before-start'
$startArgs = @{ AdbTarget = $AdbTarget }
if ($AllowThrottled) { $startArgs['AllowThrottledFunctionalRun'] = $true }
& (Join-Path $repo 'scripts\start-bloodborne-gameplay-poco-f7-pro.ps1') @startArgs 2>&1 | Tee-Object -FilePath (Join-Path $out 'start.log') | Out-Null
Log "route: gameplay reached"
for ($i = 1; $i -le $Windows; $i++) {
    $phase = 'w{0}' -f $i
    $close = ($i -eq $Windows)
    Thermal "before-$phase"
    Threads "before-$phase"
    & (Join-Path $repo 'scripts\measure-bloodborne-gameplay-poco-f7-pro.ps1') -Phase $phase -OutputDirectory (Join-Path $out $phase) -AdbTarget $AdbTarget -MeasureSeconds $MeasureSeconds -CloseAfterMeasure $close 2>&1 | Tee-Object -FilePath (Join-Path $out "$phase.log") | Out-Null
    $s = Get-Content (Join-Path $out "$phase\summary.json") -Raw | ConvertFrom-Json
    Log ("[{0}] sfFps={1:N3} present/s={2:N3} draw/s={3:N1} cores={4:N3} p0={5:N3}GHz p7={6:N3}GHz tempStart={7} tempEnd={8}" -f $phase, $s.sfFps, $s.runtimePresentCallsPerSecond, $s.runtimeDrawCallsPerSecond, $s.averageUsedCores, $s.policy0MedianGHz, $s.performancePolicyMedianGHz, $s.thermalStartC, $s.thermalEndC)
    Threads "after-$phase"
    Thermal "after-$phase"
    if (-not $close) { Start-Sleep -Seconds $GapSeconds }
}
Log "=== series $Series done"