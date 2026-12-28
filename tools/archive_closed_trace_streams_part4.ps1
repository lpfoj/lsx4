param([ValidateSet('part4','part5','part6','part7','part8','part9','part10','part11','part12','part13','part14','part15','part16','part17')][string]$Part = 'part4')
$ErrorActionPreference = 'Stop'
$deepCaptureRoot = 'C:\Users\Litesav\AppData\Local\Temp\lsx4-deep-parity-20261030'
$captureRoot = if ($Part -eq 'part12') { 'C:\Users\Litesav\AppData\Local\Temp\lsx4-primary-parity-20261029' } else { $deepCaptureRoot }
$archiveFolder = if ($Part -in @('part9','part17')) { 'D:\LProj\PetProj\artifacts\ps5-deep-parity-20261030b' } elseif ($Part -eq 'part12') { $deepCaptureRoot } else { $captureRoot }
$archiveTarget = Join-Path $archiveFolder ('completed-own-streams-'+$Part+'-20261030.zip')
$manifestTarget = Join-Path $archiveFolder ('completed-own-streams-'+$Part+'-20261030.json')
$captureNames = if ($Part -eq 'part12') {
    @('')
} elseif ($Part -eq 'part17') {
    @('own-R134PacketOS')
} elseif ($Part -eq 'part16') {
    @('own-R131FlipOS')
} elseif ($Part -eq 'part15') {
    @('own-R129ComputeOS')
} elseif ($Part -eq 'part14') {
    @('own-R126IrqOS','own-R127SlabOS')
} elseif ($Part -eq 'part13') {
    @('own-R125PrivateOS')
} elseif ($Part -eq 'part11') {
    @('own-R124DataOS')
} elseif ($Part -eq 'part10') {
    @('own-R123EopOS')
} elseif ($Part -eq 'part9') {
    @('own-R121LabelsOS')
} elseif ($Part -eq 'part8') {
    @('own-R117PassiveOS','own-R118BoundaryOS','own-R119DrainOS','own-R120CoalescedOS')
} elseif ($Part -eq 'part7') {
    @('own-R113ShapesOS','own-R114FreshOS','own-R115IndexOS')
} elseif ($Part -eq 'part6') {
    @('own-R107StreamOS','own-R108OldestOS','own-R109SamplerOS','own-R111ModuleOS','own-R112StencilOS')
} elseif ($Part -eq 'part5') {
    @('own-R103CleanDepth','own-R103CleanOS','own-R104GpuOS','own-R105WideOS','own-R106PruneOS')
} else {
    @('own-R93SchedulerOS','own-R95First','own-R96Groups','own-R100Inactive','own-R102Compact')
}
$rawNames = @('cpu.data','samples.txt','report.txt','schedule.perfetto-trace','native-logcat.txt')
if ((Test-Path -LiteralPath $archiveTarget) -or (Test-Path -LiteralPath $manifestTarget)) { throw 'Archive target already exists' }
$activeState = Get-Content -LiteralPath 'C:\Users\Litesav\AppData\Local\Temp\lsx4-primary-parity-20261029\state.json' -Raw | ConvertFrom-Json
$entries = @()
foreach ($captureName in $captureNames) {
    $folder = Join-Path $captureRoot $captureName
    if ($Part -eq 'part12') {
                                                                                
        $selectedRawNames = @(Get-ChildItem -LiteralPath $folder -File -Filter '*-logcat.txt' | Where-Object {
            $_.Name -match '^R(\d+).*\-logcat\.txt$' -and [int]$Matches[1] -le 110 -and
            $_.LastWriteTime -lt [datetime]'2026-10-30T21:00:00'
        } | Sort-Object Length -Descending | Select-Object -First 40 -ExpandProperty Name)
    } else {
        $receipt = Get-Content -LiteralPath (Join-Path $folder 'receipt.json') -Raw | ConvertFrom-Json
        if ($receipt.owner.pid -eq $activeState.pid) {
            if ($Part -notin @('part15','part16','part17') -or $activeState.status -ne 'restored') { throw 'Current capture cannot be archived' }
            $closedFolder=if($Part -eq 'part17'){'tile-admission-R134PacketOS'}elseif($Part -eq 'part16'){'tile-admission-R131FlipOS'}else{'tile-admission-R129ComputeOS'}
            $closedReceipt = Get-Content -LiteralPath (Join-Path $captureRoot ($closedFolder+'\receipt.json')) -Raw | ConvertFrom-Json
            if (-not $closedReceipt.completed -or -not $closedReceipt.guardReleased -or -not $closedReceipt.closedAndRestored) { throw 'Latest capture lacks complete normal closure proof' }
            $deviceGame = & 'C:\Users\Litesav\AppData\Local\Android\Sdk\platform-tools\adb.exe' -s '10AG263F1B001HM' shell pidof app.lsx4.android:game
            if ($deviceGame) { throw 'Own game still active' }
        }
        $selectedRawNames = $rawNames
    }
    foreach ($rawName in $selectedRawNames) {
        if (-not (Test-Path -LiteralPath (Join-Path $folder $rawName))) { continue }
        $item = Get-Item -LiteralPath (Join-Path $folder $rawName)
        if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Not a regular raw stream' }
        if ($item.FullName -ne (Join-Path $folder $rawName) -or -not $item.FullName.StartsWith($captureRoot + '\',[StringComparison]::OrdinalIgnoreCase)) { throw 'Target escaped explicit capture directory' }
        $entryName = if ($captureName) { $captureName+'/'+$rawName } else { $rawName }
        $entries += [pscustomobject]@{Path=$item.FullName;Entry=$entryName;Bytes=$item.Length;SHA256=(Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash}
    }
}
$minimumEntries = if ($Part -in @('part9','part10','part11','part13','part15','part16','part17')) { 5 } else { 10 }
if ($entries.Count -lt $minimumEntries) { throw 'Too few expected completed raw streams' }
Add-Type -AssemblyName System.IO.Compression
$archive = [IO.Compression.ZipFile]::Open($archiveTarget,[IO.Compression.ZipArchiveMode]::Create)
try {
    foreach ($entry in $entries) {
        [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive,$entry.Path,$entry.Entry,[IO.Compression.CompressionLevel]::Optimal) | Out-Null
    }
} finally { $archive.Dispose() }
$archive = [IO.Compression.ZipFile]::OpenRead($archiveTarget)
try {
    if ($archive.Entries.Count -ne $entries.Count) { throw 'Archive entry count differs' }
    foreach ($entry in $entries) {
        $saved = $archive.GetEntry($entry.Entry)
        if (-not $saved -or $saved.Length -ne $entry.Bytes) { throw 'Archive length differs' }
        $stream = $saved.Open()
        $sha = [Security.Cryptography.SHA256]::Create()
        try { $actual = [Convert]::ToHexString($sha.ComputeHash($stream)) } finally { $stream.Dispose(); $sha.Dispose() }
        if ($actual -ne $entry.SHA256) { throw 'Archive roundtrip SHA256 differs' }
    }
} finally { $archive.Dispose() }
$receipt = [pscustomobject]@{Archive=$archiveTarget;Recoverable=$true;RoundtripVerified=$true;Sources=$entries;ArchiveSHA256=(Get-FileHash -LiteralPath $archiveTarget -Algorithm SHA256).Hash}
[IO.File]::WriteAllText($manifestTarget,($receipt | ConvertTo-Json -Depth 5))
foreach ($entry in $entries) {
    $resolved = (Get-Item -LiteralPath $entry.Path).FullName
    if ($resolved -ne $entry.Path -or -not $resolved.StartsWith($captureRoot + '\',[StringComparison]::OrdinalIgnoreCase)) { throw 'Deletion target escaped explicit capture directory' }
    if ((Get-FileHash -LiteralPath $resolved -Algorithm SHA256).Hash -ne $entry.SHA256) { throw 'Source changed after archive verification' }
    Remove-Item -LiteralPath $resolved
}
[pscustomobject]@{Files=$entries.Count;FreedBytes=($entries | Measure-Object Bytes -Sum).Sum;ArchiveBytes=(Get-Item -LiteralPath $archiveTarget).Length;Archive=$archiveTarget;Recoverable=$true} | ConvertTo-Json
