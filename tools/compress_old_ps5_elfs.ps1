$ErrorActionPreference='Stop'
$taskCompressRoot='C:\Users\Litesav\AppData\Local\Temp'
$taskCompressedCount=0
$taskCompressedBytes=0L
foreach($taskVersion in @(64..129)){
    $taskFolder=Join-Path $taskCompressRoot ('lsx4-sons-r'+$taskVersion+'-20261028')
    foreach($taskName in @('liblsx4_executor_ps5_android.so','liblsx4_executor_ps5_android.so.linked')){
        $taskPath=Join-Path $taskFolder $taskName
        if(-not(Test-Path -LiteralPath $taskPath)){continue}
        $taskItem=Get-Item -LiteralPath $taskPath
        if($taskItem.FullName-ne$taskPath-or$taskItem.PSIsContainer-or
           ($taskItem.Attributes-band[IO.FileAttributes]::ReparsePoint)){throw 'ELF compression target not a regular exact file'}
        $taskBefore=(Get-FileHash -LiteralPath $taskPath -Algorithm SHA256).Hash
                                                                            
                                                                                
        & compact.exe /C /I /Q $taskPath | Out-Null
        if($LASTEXITCODE-ne0){throw 'NTFS compression failed'}
        if((Get-FileHash -LiteralPath $taskPath -Algorithm SHA256).Hash-ne$taskBefore){throw 'ELF bytes changed'}
        $taskAfter=Get-Item -LiteralPath $taskPath
        if($taskAfter.Attributes-band[IO.FileAttributes]::ReparsePoint){throw 'Unexpected reparse point'}
        ++$taskCompressedCount;$taskCompressedBytes+=$taskItem.Length
        Write-Output ('Verified unchanged ELF '+$taskVersion+' '+$taskName)
    }
}
[pscustomobject]@{Files=$taskCompressedCount;LogicalBytes=$taskCompressedBytes;BytesAndPathsUnchanged=$true;DeletedFiles=0}|ConvertTo-Json
