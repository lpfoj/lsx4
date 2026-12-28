[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Experiment,
    [Parameter(Mandatory = $true)][string]$ControlMarker,
    [int]$Windows = 3,
    [int]$MeasureSeconds = 12,
    [int]$GapSeconds = 20,
    [int]$BetweenRunsSeconds = 15,
    [string]$AdbTarget = 'adb-65d16af6-M4anBX._adb-tls-connect._tcp',
    [string[]]$Order = @('a1', 'b', 'a2')
)
                                                                                      
                                                                                                  
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$pkg = 'app.lsx4.android'
function Marker([bool]$present) {
    if ($present) { & adb -s $AdbTarget shell run-as $pkg touch "files/lsx4-home/$ControlMarker" | Out-Null }
    else { & adb -s $AdbTarget shell run-as $pkg rm -f "files/lsx4-home/$ControlMarker" | Out-Null }
    & adb -s $AdbTarget shell run-as $pkg ls "files/lsx4-home/$ControlMarker" 2>$null | Out-Null
    $state = if ($LASTEXITCODE -eq 0) { 'present' } else { 'absent' }
    "marker $ControlMarker : $state"
}
foreach ($leg in $Order) {
    $control = ($leg -eq 'b')
    Marker $control
    $series = "$Experiment-$leg"
    "=== $series (control=$control) $(Get-Date -Format 'HH:mm:ss')"
    & adb -s $AdbTarget logcat -c
    try {
        & (Join-Path $repo 'tools\opt-poco-run.ps1') -Series $series -Windows $Windows -MeasureSeconds $MeasureSeconds -GapSeconds $GapSeconds -AdbTarget $AdbTarget -AllowThrottled *>&1 | Tee-Object -FilePath (Join-Path $repo "artifacts\opt-poco\$series.console.log") | Out-Null
    } catch {
        "LEG FAILED $series : $($_.Exception.Message)"
    }
    New-Item -ItemType Directory -Force (Join-Path $repo "artifacts\opt-poco\$series") | Out-Null
    & adb -s $AdbTarget logcat -d -v time 2>$null | Out-File (Join-Path $repo "artifacts\opt-poco\$series\logcat-full.txt") -Encoding utf8
    & adb -s $AdbTarget shell am force-stop --user 0 $pkg | Out-Null
    $runlog = Join-Path $repo "artifacts\opt-poco\$series\run.log"
    if (Test-Path $runlog) { Get-Content $runlog | Where-Object { $_ -match '^\d\d:\d\d:\d\d \[w\d\]' } }
    Start-Sleep -Seconds $BetweenRunsSeconds
}
Marker $false