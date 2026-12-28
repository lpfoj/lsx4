[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Series,
    [switch]$DisableInline,
    [int]$GameplaySeconds = 45,
    [string]$AdbTarget = 'adb-65d16af6-M4anBX._adb-tls-connect._tcp'
)
                                                                     
                                                                                   
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$pkg = 'app.lsx4.android'
$out = Join-Path $repo "artifacts\opt-poco\$Series"
New-Item -ItemType Directory -Force $out | Out-Null
& adb -s $AdbTarget shell run-as $pkg touch files/lsx4-home/run-diag-fex-hle-thunk-admission | Out-Null
if ($DisableInline) { & adb -s $AdbTarget shell run-as $pkg touch files/lsx4-home/run-disable-guest-inline-time | Out-Null }
else { & adb -s $AdbTarget shell run-as $pkg rm -f files/lsx4-home/run-disable-guest-inline-time | Out-Null }
"$Series census: disableInline=$($DisableInline.IsPresent)"
& adb -s $AdbTarget logcat -c
try {
    & (Join-Path $repo 'tools\opt-poco-run.ps1') -Series "$Series-route" -Windows 1 -MeasureSeconds 6 -GapSeconds 0 -AdbTarget $AdbTarget -AllowThrottled *>&1 | Out-File (Join-Path $out 'route.log')
} catch { "route note: $($_.Exception.Message)" }
$gp = (& adb -s $AdbTarget shell pidof ($pkg + ':game') | Out-String).Trim()
if ($gp) {
    Start-Sleep -Seconds $GameplaySeconds
    & adb -s $AdbTarget shell am force-stop --user 0 $pkg | Out-Null
}
                                                                  
$lines = & adb -s $AdbTarget logcat -d -v time -s LSX4Native:I LSX4:I LSX4Mutex:I 2>$null
$census = $lines | Where-Object { $_ -match 'EXECUTOR_FEX_HLE_THUNK_ADMISSION' }
$census | Out-File (Join-Path $out 'census.txt') -Encoding utf8
$inline = $lines | Where-Object { $_ -match 'EXECUTOR_GUEST_INLINE_TIME' }
$inline | Out-File (Join-Path $out 'inline.txt') -Encoding utf8
($lines | Where-Object { $_ -match 'JIT launch result|Runtime status|EXECUTOR_FEX_signal] delivery rejected|ErrorDeviceLost' } | Select-Object -First 20) | Out-File (Join-Path $out 'events.txt') -Encoding utf8
"census lines: $($census.Count); inline lines: $($inline.Count); gamePid: $gp"
$census | Select-Object -Last 1 | ForEach-Object { $_.Substring(0, [Math]::Min(400, $_.Length)) }
& adb -s $AdbTarget shell run-as $pkg rm -f files/lsx4-home/run-diag-fex-hle-thunk-admission | Out-Null
& adb -s $AdbTarget shell run-as $pkg rm -f files/lsx4-home/run-disable-guest-inline-time | Out-Null
