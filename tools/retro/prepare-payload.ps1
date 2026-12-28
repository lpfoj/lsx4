$ErrorActionPreference='Stop'
$repo=(Resolve-Path (Join-Path $PSScriptRoot '../..')).Path.Replace('\','/')
$task=Join-Path $env:LOCALAPPDATA 'Temp/lsx4-gold-retro-20261116'
$payload=$repo+'/artifacts/gold-retro-runtime'
$psp=$task+'/sources/ppsspp-8e93f9ad71c645cb77047fe1bd75bfb925f83580'
$ps1=$task+'/sources/pcsx_rearmed'
$lib=$payload+'/lib/arm64-v8a'
$licenses=$payload+'/assets/licenses/gold-retro'
New-Item -ItemType Directory -Path $lib,$licenses,($payload+'/assets/retro') -Force|Out-Null
Copy-Item -LiteralPath ($task+'/host-build/libretrodroid/liblibretrodroid.so') -Destination ($lib+'/liblibretrodroid.so') -Force
Copy-Item -LiteralPath ($ps1+'/libs/arm64-v8a/libretro.so') -Destination ($lib+'/libpcsx_rearmed_libretro_android.so') -Force
$pspCore=$task+'/psp-build/ppsspp_libretro_android.so'
if(!(Test-Path -LiteralPath $pspCore)){$pspCore='I:/LSX4-Retro-Build-20261116/psp-build/ppsspp_libretro_android.so'}
Copy-Item -LiteralPath $pspCore -Destination ($lib+'/libppsspp_libretro_android.so') -Force
& 'C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin/llvm-strip.exe' '--strip-unneeded' ($lib+'/libppsspp_libretro_android.so') ($lib+'/liblibretrodroid.so')
if($LASTEXITCODE){throw 'Retro strip failed'}
if(!(Test-Path -LiteralPath ($payload+'/assets/retro/PPSSPP'))){Copy-Item -LiteralPath ($psp+'/assets') -Destination ($payload+'/assets/retro/PPSSPP') -Recurse}
Copy-Item -LiteralPath ($psp+'/LICENSE.TXT') -Destination ($licenses+'/PPSSPP-LICENSE.txt') -Force
Copy-Item -LiteralPath ($psp+'/ffmpeg/COPYING.LGPLv2.1') -Destination ($licenses+'/FFmpeg-LGPL-2.1.txt') -Force
Copy-Item -LiteralPath ($ps1+'/COPYING') -Destination ($licenses+'/PCSX-ReARMed-COPYING.txt') -Force
Copy-Item -LiteralPath ($repo+'/LICENSES/LibretroDroid-GPL-3.0.txt') -Destination ($licenses+'/LibretroDroid-GPL-3.0.txt') -Force
Copy-Item -LiteralPath ($repo+'/third_party/libretrodroid/libretrodroid/oboe/LICENSE') -Destination ($licenses+'/Oboe-Apache-2.0.txt') -Force
Copy-Item -LiteralPath ($PSScriptRoot+'/NOTICE.txt') -Destination ($licenses+'/NOTICE.txt') -Force
Write-Output 'Payload libraries, replacement assets and licenses staged. Generate and verify manifest before packaging.'
