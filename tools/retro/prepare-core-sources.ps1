$ErrorActionPreference='Stop'
$task=Join-Path $env:LOCALAPPDATA 'Temp/lsx4-gold-retro-20261116'
$source=$task+'/sources/ppsspp-8e93f9ad71c645cb77047fe1bd75bfb925f83580'
$modules=@(
  @('ext/armips','Kingcom/armips','a8d71f0f279eb0d30ecf6af51473b66ae0cf8e8d'),
  @('ext/armips/ext/filesystem','Kingcom/filesystem','3f1c185ab414e764c694b8171d1c4d8c5c437517'),
  @('ext/glslang','KhronosGroup/glslang','b34f619e1c85810dcb3c578107d2e48ba4ee2b37'),
  @('ext/SPIRV-Cross','KhronosGroup/SPIRV-Cross','4212eef67ed0ca048cb726a6767185504e7695e5'),
  @('ext/cpu_features','google/cpu_features','fd4ffc1632db7b4e763bd28ffa6fc9d761cf3587'),
  @('ext/rapidjson','Tencent/rapidjson','73063f5002612c6bf64fe24f851cd5cc0d83eef9'),
  @('ext/rcheevos','hrydgard/rcheevos','88a671e3091b8a02cdda136d4de0345524fd2387'),
  @('ext/zstd','facebook/zstd','63779c798237346c2b245c546c40b72a5a5913fe'),
  @('ext/libchdr','rtissera/libchdr','26d27ca4903aaccd3ef41337b29bf5ecafb1f0ca'),
  @('ext/naett','erkkah/naett','cd717c2d04eee6fc86c5efc8b3012854a1d66902'),
  @('ext/miniupnp','hrydgard/miniupnp','3a87be33e797ba947b2b2a5f8d087f6c3ff4d93e'),
  @('ext/libadrenotools','bylaws/libadrenotools','deec5f75ee1a8ccbe32c8780b1d17284fc87b0f1'),
  @('ext/libadrenotools/lib/linkernsbypass','bylaws/liblinkernsbypass','2f8df932534999196751dde3e0302f83ef1f4513'),
  @('ffmpeg','hrydgard/ppsspp-ffmpeg','82049cca2e4c1516ed00a77b502a21f91b7843f4'),
  @('libretro/libretro-common','libretro/libretro-common','2a4b12d1a3aa69f521b8322ef48b23a4a585b38c')
)
Add-Type -AssemblyName System.IO.Compression.FileSystem
function Extract-Pinned([string]$repo,[string]$commit,[string]$target){
  $zip=$task+'/source-'+$repo.Replace('/','-')+'-'+$commit+'.zip'
  if($repo -eq 'hrydgard/ppsspp-ffmpeg' -and (Test-Path -LiteralPath ('I:/LSX4-Retro-Build-20261116/'+[IO.Path]::GetFileName($zip)))){$zip='I:/LSX4-Retro-Build-20261116/'+[IO.Path]::GetFileName($zip)}
  if(!(Test-Path -LiteralPath $zip)){Invoke-WebRequest -Uri ('https://codeload.github.com/'+$repo+'/zip/'+$commit) -OutFile $zip}
  $absolute=[IO.Path]::GetFullPath($target)+[IO.Path]::DirectorySeparatorChar
  if(!$absolute.StartsWith([IO.Path]::GetFullPath($task)+[IO.Path]::DirectorySeparatorChar)){throw 'Source extraction outside task'}
  $archive=[IO.Compression.ZipFile]::OpenRead($zip)
  try{foreach($entry in $archive.Entries){
    $slash=$entry.FullName.IndexOf('/'); if($slash -lt 0 -or !$entry.Name){continue}
    $relative=$entry.FullName.Substring($slash+1)
    if($repo -eq 'hrydgard/ppsspp-ffmpeg' -and $relative -match '^(blackberry|ios|linux|Windows|Windows10|macos|android/(armv7|x86|x86_64))/'){continue}
    $output=[IO.Path]::GetFullPath([IO.Path]::Combine($target,$relative))
    if(!$output.StartsWith($absolute)){throw 'Archive path traversal'}
    if(Test-Path -LiteralPath $output){continue}
    [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($output))|Out-Null
    [IO.Compression.ZipFileExtensions]::ExtractToFile($entry,$output,$false)
  }}finally{$archive.Dispose()}
  Write-Output ('Prepared '+$repo+' '+$commit)
}
foreach($module in $modules){Extract-Pinned $module[1] $module[2] ($source+'/'+$module[0])}
$pcsx='7b0e8f8fadfbce3d170d195b9d9eecaabfa08c8e'
Extract-Pinned 'libretro/pcsx_rearmed' $pcsx ($task+'/sources/pcsx_rearmed')
Write-Output ('PCSX_SOURCE_COMMIT='+$pcsx)
