[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$AdbTarget,
    [string]$AdbPath = 'adb',
                                                                               
    [switch]$KeepLegacyGlobalMarkers
)

$ErrorActionPreference = 'Stop'
function Invoke-Device {
    param([string[]]$Arguments)
    $result = & $AdbPath -s $AdbTarget @Arguments
    if ($LASTEXITCODE -ne 0) { throw "adb failed: $($Arguments -join ' ')" }
    return $result
}

$soc = (Invoke-Device -Arguments @('shell', 'getprop', 'ro.soc.model') | Out-String).Trim()
$serial = (Invoke-Device -Arguments @('shell', 'getprop', 'ro.serialno') | Out-String).Trim()
if ($soc -ne 'SM8650' -or $serial -ne '65d16af6') {
    throw "This retained profile is validated for the dedicated POCO only (got $soc / $serial)."
}
$package = 'app.lsx4.android'
$runtimeHomePath = 'files/lsx4-home'
$titleDirectory = "$runtimeHomePath/title-markers/CUSA03173"
$markers = @(
    'run-enable-ctx-reg-change-notify-ab',
    'run-enable-stage-bind-reuse-ab',
    'run-enable-stage-bind-reuse-refresh-ab',
    'run-enable-dma-clean-epoch-skip-ab',
    'run-enable-dma-dirty-sweep-ab',
    'run-enable-obtain-buffer-memo-ab',
    'run-enable-obtain-buffer-memo-range-ab',
    'run-enable-hle-copy-cpu-batch-ab',
    'run-enable-tracker-lockfree-query-ab',
    'run-enable-hash-fast-demote-ab',
    'run-enable-hash-bounce-aware-ab',
    'run-enable-hash-tracked-pages',
    'run-enable-fex-terminal-thunk-dynamic-reg-elision'
)

                                                                
Invoke-Device -Arguments @('shell', 'am', 'force-stop', '--user', '0', $package) | Out-Null
Invoke-Device -Arguments @('shell', 'run-as', $package, 'mkdir', '-p', $titleDirectory) | Out-Null
foreach ($marker in $markers) {
    Invoke-Device -Arguments @('shell', 'run-as', $package, 'touch', "$titleDirectory/$marker") | Out-Null
    if (-not $KeepLegacyGlobalMarkers) {
        Invoke-Device -Arguments @('shell', 'run-as', $package, 'rm', '-f', "$runtimeHomePath/$marker") | Out-Null
    }
}
                                                                          
                                                                         
Invoke-Device -Arguments @('shell', 'run-as', $package, 'touch', "$runtimeHomePath/run-sm8650-a750-bb-dma-clean-epoch-diag") | Out-Null
$actual = @(Invoke-Device -Arguments @('shell', 'run-as', $package, 'ls', $titleDirectory))
foreach ($marker in $markers) {
    if ($actual -notcontains $marker) { throw "Profile verification failed: $marker" }
}
[pscustomobject]@{
    device = $serial
    soc = $soc
    title = 'CUSA03173'
    enabled = $markers
    legacyGlobalMarkersRetained = [bool]$KeepLegacyGlobalMarkers
    resolutionChanged = $false
    experimentalDirtyPageJitEnabled = $false
} | ConvertTo-Json -Depth 4
