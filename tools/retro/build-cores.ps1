$ErrorActionPreference='Stop'
$task=Join-Path $env:LOCALAPPDATA 'Temp/lsx4-gold-retro-20261116'
$repo=(Resolve-Path (Join-Path $PSScriptRoot '../..')).Path.Replace('\','/')
$ndk='C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/29.0.14206865'
$cmake='C:/Users/Litesav/AppData/Local/Android/Sdk/cmake/3.22.1/bin/cmake.exe'
$common=@('-G','Ninja','-DCMAKE_MAKE_PROGRAM=C:/Users/Litesav/AppData/Local/Android/Sdk/cmake/3.22.1/bin/ninja.exe',('-DCMAKE_TOOLCHAIN_FILE='+$ndk+'/build/cmake/android.toolchain.cmake'),'-DANDROID_ABI=arm64-v8a','-DANDROID_PLATFORM=android-26','-DANDROID_STL=c++_shared','-DCMAKE_BUILD_TYPE=Release')
& $cmake -S ($repo+'/android-app/retro-native') -B ($task+'/host-build') @common
if($LASTEXITCODE){throw 'Host configure failed'}
& $cmake --build ($task+'/host-build') --target libretrodroid -j4
if($LASTEXITCODE){throw 'Host build failed'}
$source=$task+'/sources/pcsx_rearmed'
& ($ndk+'/ndk-build.cmd') ('NDK_PROJECT_PATH='+$source) ('APP_BUILD_SCRIPT='+$source+'/jni/Android.mk') ('NDK_APPLICATION_MK='+$source+'/jni/Application.mk') APP_ABI=arm64-v8a APP_PLATFORM=android-26 NDK_DEBUG=0 APP_SUPPORT_FLEXIBLE_PAGE_SIZES=true ('APP_CFLAGS=-I'+$repo+'/tools/retro/include') -j4
if($LASTEXITCODE){throw 'PS1 build failed'}
& $cmake -S ($task+'/sources/ppsspp-8e93f9ad71c645cb77047fe1bd75bfb925f83580') -B ($task+'/psp-build') @common -DLIBRETRO=ON -DUSING_GLES2=ON -DUSE_SYSTEM_LIBPNG=OFF -DUSE_DISCORD=OFF -DUNITTEST=OFF -DSIMULATOR=OFF -DHEADLESS=OFF -DOPENXR=OFF '-DCMAKE_SHARED_LINKER_FLAGS=-Wl,-z,max-page-size=16384' '-DCMAKE_C_FLAGS=-DHAVE_UNISTD_H=1' ('-DCMAKE_PROJECT_PPSSPP_INCLUDE='+$repo+'/android-app/retro-native/ppsspp-android-pages.cmake')
if($LASTEXITCODE){throw 'PSP configure failed'}
& $cmake --build ($task+'/psp-build') --target ppsspp_libretro -j4
if($LASTEXITCODE){throw 'PSP build failed'}
