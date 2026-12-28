"""Plan (default) or execute a fresh Android build of the restored driver."""
import argparse,hashlib,json,os,subprocess,sys
from pathlib import Path
import prepare_sources
HERE=Path(__file__).resolve().parent
OPTIONS=['--buildtype=release','--wrap-mode=nofallback','-Dvulkan-drivers=freedreno','-Dgallium-drivers=','-Dplatforms=android','-Dandroid-stub=true','-Dplatform-sdk-version=26','-Dvideo-codecs=','-Dllvm=disabled','-Dfreedreno-kmds=kgsl','-Dexpat=disabled','-Dxmlconfig=disabled','-Dgbm=disabled','-Degl=disabled','-Dgles1=disabled','-Dgles2=disabled','-Dopengl=false','-Dzlib=disabled','-Dzstd=disabled','-Dshader-cache=disabled','-Dvalgrind=disabled','-Dlibunwind=disabled','-Dbuild-tests=false',"-Dc_link_args=['-lz']","-Dcpp_link_args=['-static-libstdc++','-lz']"]
def main():
 p=argparse.ArgumentParser(description=__doc__)
 for flag in ['source','build','ndk','glslang','winflex-dir','venv']:p.add_argument('--'+flag,type=Path,required=True)
 p.add_argument('--variant',choices=['control','candidate'],required=True);p.add_argument('--execute',action='store_true');p.add_argument('--jobs',type=int,default=2)
 p.add_argument('--vcvars',type=Path,help='Optional vcvars64.bat; otherwise run from an initialized VS 2022 developer environment')
 a=p.parse_args();manifest,_=prepare_sources.recipe(a.variant)
 if a.build.exists()or a.build.is_symlink():p.error('Build must be a nonexistent directory; no implicit cleaning/reconfiguration')
 if a.jobs<1:p.error('--jobs must be positive')
 source=prepare_sources.verify(a.source,a.variant)
 requirements=HERE/'requirements-build.txt'
 if prepare_sources.filehash(requirements)!=manifest['toolchain']['requirementsSha256']:raise ValueError('Build requirements changed')
 expected={line.split('==',1)[0].casefold():line.split('==',1)[1]for line in requirements.read_text().splitlines()if '=='in line}
 frozen=subprocess.check_output([str(a.venv/'Scripts/python.exe'),'-m','pip','freeze'],text=True)
 actual={line.split('==',1)[0].casefold():line.split('==',1)[1]for line in frozen.splitlines()if '=='in line}
 if any(actual.get(name)!=version for name,version in expected.items()):raise ValueError('Pinned build Python packages differ')
 ndk=a.ndk/'toolchains/llvm/prebuilt/windows-x86_64'
 locations={'clang':ndk/'bin/clang.exe','clangpp':ndk/'bin/clang++.exe','lld':ndk/'bin/ld.lld.exe','glslang':a.glslang,'winflex':a.winflex_dir/'win_flex.exe','winbison':a.winflex_dir/'win_bison.exe'}
 for name,path in locations.items():
  if prepare_sources.filehash(path)!=manifest['toolchain']['hostTools'][name]['sha256']:raise ValueError('Pinned tool differs: '+name)
 cross=a.build/'android-r27c.ini';native=a.build/'native-tools.ini'
 cross_text=f'''[binaries]
c = ['{ndk.as_posix()}/bin/clang.exe', '--target=aarch64-linux-android26']
cpp = ['{ndk.as_posix()}/bin/clang++.exe', '--target=aarch64-linux-android26']
ar = '{ndk.as_posix()}/bin/llvm-ar.exe'
strip = '{ndk.as_posix()}/bin/llvm-strip.exe'
nm = '{ndk.as_posix()}/bin/llvm-nm.exe'
[properties]
needs_exe_wrapper = true
[host_machine]
system = 'android'
cpu_family = 'aarch64'
cpu = 'armv8-a'
endian = 'little'
[built-in options]
c_args = ['-D_FILE_OFFSET_BITS=64']
cpp_args = ['-D_FILE_OFFSET_BITS=64']
c_link_args = ['-lz']
cpp_link_args = ['-static-libstdc++', '-lz']
'''
 native_text="[binaries]\nglslangValidator = '"+a.glslang.as_posix()+"'\n"
 setup=[str(a.venv/'Scripts/python.exe'),'-m','mesonbuild.mesonmain','setup',str(a.build),str(a.source),'--cross-file='+str(cross),'--native-file='+str(native)]+OPTIONS
 build=[str(a.venv/'Scripts/ninja.exe'),'-C',str(a.build),'-j',str(a.jobs),'src/freedreno/vulkan/libvulkan_freedreno.so']
 proof=dict(source=source,setup=setup,build=build,pinnedTools=locations,execute=a.execute)
 print(json.dumps(proof,default=str,indent=2),flush=True)
 if not a.execute:return
 env=os.environ.copy()
 if a.vcvars:
  vcvars=str(a.vcvars.resolve())
  if not a.vcvars.is_file()or any(c in vcvars for c in '\n\r"&|<>^%!'):raise ValueError('Unsupported vcvars path')
  result=subprocess.run(f'"{env.get("COMSPEC","cmd.exe")}" /d /s /c ""{vcvars}" >nul && set"',capture_output=True,text=True,encoding='mbcs',check=True)
  for line in result.stdout.splitlines():
   if '='in line and not line.startswith('='):
    key,value=line.split('=',1);env[key.upper()]=value
 env['PATH']=str(a.venv/'Scripts')+';'+str(a.winflex_dir)+';C:/Program Files/LLVM/bin;'+env.get('PATH','')
 env['CC_FOR_BUILD']='clang-cl';env['CXX_FOR_BUILD']='clang-cl';env['PYTHONUTF8']='1';env['MESA_GIT_SHA1_OVERRIDE']=manifest['upstream']['commit']
 for key in ['CC','CXX','AR','LD']:env.pop(key,None)
 a.build.mkdir(parents=True,exist_ok=False)
 cross.write_text(cross_text);native.write_text(native_text)
 for name,command in [('setup',setup),('build',build)]:
  with (a.build/(name+'.log')).open('wb')as log:subprocess.run(command,env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
 prepare_sources.verify(a.source,a.variant)
 elf=a.build/'src/freedreno/vulkan/libvulkan_freedreno.so'
 proof['artifact']=dict(path=str(elf),sha256=prepare_sources.filehash(elf),bytes=elf.stat().st_size)
 (a.build/'build-receipt.json').write_text(json.dumps(proof,default=str,indent=2)+'\n')
 print('ANDROID_TURNIP_RECIPE_BUILD_PASS',proof['artifact'],flush=True)
if __name__=='__main__':main()
