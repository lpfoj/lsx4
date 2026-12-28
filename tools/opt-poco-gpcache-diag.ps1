[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Series,
    [string[]]$Markers = @(),
    [int]$GameplaySeconds = 30,
    [string]$AdbTarget = 'adb-65d16af6-M4anBX._adb-tls-connect._tcp'
)
                                                                                                 
                                                                                          
                                                                                      
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$pkg = 'app.lsx4.android'
$out = Join-Path $repo "artifacts\opt-poco\$Series"
New-Item -ItemType Directory -Force $out | Out-Null
function RunAs([string]$c) { & adb -s $AdbTarget shell "run-as $pkg $c" }
try {
    RunAs 'touch files/lsx4-home/run-diag-gp-cache-telemetry' | Out-Null
    foreach ($m in $Markers) { RunAs "touch files/lsx4-home/$m" | Out-Null }
    & adb -s $AdbTarget logcat -c
    & (Join-Path $repo 'scripts\start-bloodborne-gameplay-poco-f7-pro.ps1') -AdbTarget $AdbTarget -AllowThrottledFunctionalRun -SkipPerformanceCeiling -TimeoutSeconds 150 -ProofSnapshotSeconds 20 *>&1 | Out-File (Join-Path $out 'route.log')
    $gp = (& adb -s $AdbTarget shell "pidof ${pkg}:game" | Out-String).Trim()
    if ($gp) { Start-Sleep -Seconds $GameplaySeconds }
    & adb -s $AdbTarget logcat -d -s LSX4Native:I 2>$null | Where-Object { $_ -match 'GP_CACHE_TELEMETRY|EXECUTOR_LIVE_QUIET' } | Out-File (Join-Path $out 'gpcache.txt') -Encoding utf8
    & adb -s $AdbTarget shell "am force-stop --user 0 $pkg" | Out-Null
} finally {
    foreach ($m in $Markers) { RunAs "rm -f files/lsx4-home/$m" | Out-Null }
    RunAs 'rm -f files/lsx4-home/run-diag-gp-cache-telemetry' | Out-Null
    "telemetry marker removed; run-live-quiet present: $((RunAs 'ls files/lsx4-home/run-live-quiet 2>/dev/null' | Out-String).Trim() -ne '')"
}
Get-Content (Join-Path $out 'gpcache.txt') | Select-Object -Last 2 | ForEach-Object { $_ -replace '^[^\[]*', '' }
