param([ValidateSet('a','b')][string]$Batch='a')
$ErrorActionPreference='Stop'
$taskTempRoot='C:\Users\Litesav\AppData\Local\Temp'
$taskArchive=Join-Path $taskTempRoot ('lsx4-closed-ps5-objects-20261031-'+$Batch+'.zip')
$taskManifest=$taskArchive+'.json'
if((Test-Path -LiteralPath $taskArchive)-or(Test-Path -LiteralPath $taskManifest)){throw 'Archive exists'}
$taskVersions=if($Batch -eq 'a'){@(112..119)}else{@(120..128)+130}
$taskEntries=@()
foreach($taskVersion in $taskVersions){
    $taskFolder=Join-Path $taskTempRoot ('lsx4-sons-r'+$taskVersion+'-20261028')
    if(-not(Test-Path -LiteralPath $taskFolder)){continue}
    $taskDirectory=Get-Item -LiteralPath $taskFolder
    if($taskDirectory.Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'Directory link refused'}
    foreach($taskName in @('runtime_api.ps5.o','vulkan_presenter.ps5.o','gen5_compute_recompiler.ps5.o')){
        $taskPath=Join-Path $taskFolder $taskName
        if(-not(Test-Path -LiteralPath $taskPath)){continue}
        $taskItem=Get-Item -LiteralPath $taskPath
        if($taskItem.PSIsContainer-or($taskItem.Attributes-band[IO.FileAttributes]::ReparsePoint)-or
           $taskItem.FullName-ne$taskPath-or-not$taskItem.FullName.StartsWith($taskTempRoot+'\',[StringComparison]::OrdinalIgnoreCase)){throw 'Object target escaped exact folder'}
        $taskEntries+=[pscustomobject]@{Path=$taskItem.FullName;Entry=$taskDirectory.Name+'/'+$taskName;Bytes=$taskItem.Length;SHA256=(Get-FileHash -LiteralPath $taskPath -Algorithm SHA256).Hash}
    }
}
if($taskEntries.Count-lt3){throw 'Expected old object files absent'}
Add-Type -AssemblyName System.IO.Compression
$taskZip=[IO.Compression.ZipFile]::Open($taskArchive,[IO.Compression.ZipArchiveMode]::Create)
try{foreach($taskEntry in $taskEntries){[IO.Compression.ZipFileExtensions]::CreateEntryFromFile($taskZip,$taskEntry.Path,$taskEntry.Entry,[IO.Compression.CompressionLevel]::Optimal)|Out-Null}}finally{$taskZip.Dispose()}
$taskZip=[IO.Compression.ZipFile]::OpenRead($taskArchive)
try{
    if($taskZip.Entries.Count-ne$taskEntries.Count){throw 'Archive entry count differs'}
    foreach($taskEntry in $taskEntries){
        $taskSaved=$taskZip.GetEntry($taskEntry.Entry)
        if(-not$taskSaved-or$taskSaved.Length-ne$taskEntry.Bytes){throw 'Archived object size differs'}
        $taskStream=$taskSaved.Open();$taskSha=[Security.Cryptography.SHA256]::Create()
        try{$taskDigest=[Convert]::ToHexString($taskSha.ComputeHash($taskStream))}finally{$taskStream.Dispose();$taskSha.Dispose()}
        if($taskDigest-ne$taskEntry.SHA256){throw 'Object archive roundtrip SHA256 differs'}
    }
}finally{$taskZip.Dispose()}
$taskReceipt=[pscustomobject]@{Recoverable=$true;RoundtripVerified=$true;Archive=$taskArchive;Sources=$taskEntries;ArchiveSHA256=(Get-FileHash -LiteralPath $taskArchive -Algorithm SHA256).Hash}
[IO.File]::WriteAllText($taskManifest,($taskReceipt|ConvertTo-Json -Depth 5))
foreach($taskEntry in $taskEntries){
    $taskResolved=(Get-Item -LiteralPath $taskEntry.Path).FullName
    if($taskResolved-ne$taskEntry.Path-or-not$taskResolved.StartsWith($taskTempRoot+'\',[StringComparison]::OrdinalIgnoreCase)-or
       (Get-FileHash -LiteralPath $taskResolved -Algorithm SHA256).Hash-ne$taskEntry.SHA256){throw 'Object changed before removal'}
    Remove-Item -LiteralPath $taskResolved
}
[pscustomobject]@{Files=$taskEntries.Count;OriginalBytes=($taskEntries|Measure-Object Bytes -Sum).Sum;ArchiveBytes=(Get-Item -LiteralPath $taskArchive).Length;Recoverable=$true}|ConvertTo-Json
