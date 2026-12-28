"""Compile crash-fix cores without replacing installed or canonical libraries."""
import hashlib
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.android_native_media_profile import (PROFILE_NAME, capture_reference, load_reference, verify_target as verify_media_target)
OUT = Path('C:/Users/Litesav/AppData/Local/Temp/lsx4-play-crash-fixes-20261031/cores')
CMAKE = Path('C:/Program Files/Microsoft Visual Studio/2022/Community/Common7/IDE/CommonExtensions/Microsoft/CMake/CMake/bin/cmake.exe')
SDK = Path('C:/Users/Litesav/AppData/Local/Android/Sdk')
NINJA = SDK/'cmake/3.22.1/bin/ninja.exe'
sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()


def artifact_hash(path):
    return sha(path) if path.exists() else None


def inputs(root=ROOT):
    paths = [root/'CMakeLists.txt']
    if (root/'externals/CMakeLists.txt').is_file():
        paths.append(root/'externals/CMakeLists.txt')
    for tree in ('src', 'cmake', 'funnel-arm/src', 'funnel-arm/cmake', 'externals/arm-asr',
                 'third_party/gen5_shader_translator'):
        paths += [p for p in (root/tree).rglob('*') if p.suffix in
                  ('.cpp','.h','.inl','.in','.txt','.cmake','.comp','.glsl','.vert','.frag','.geom','.tesc','.tese')]
    return {str(p.relative_to(root)):sha(p) for p in sorted(set(paths))}


def run(command, log):
    print('Running', log, flush=True)
    with (OUT/log).open('w', encoding='utf-8') as stream:
        subprocess.run(list(map(str,command)),cwd=ROOT,check=True,stdout=stream,stderr=subprocess.STDOUT)


def main():
    global OUT
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--resume',action='store_true')
    parser.add_argument('--reference-proof-dir',type=Path,required=True,help='Preserve the media dependencies and codec coverage of this accepted native build')
    parser.add_argument('--output',type=Path)
    parser.add_argument('--ps4-symbols-dir',type=Path)
    parser.add_argument('--build-root',type=Path,help='Use separately configured Android build directories without replacing canonical builds')
    parser.add_argument('--jobs',type=int,default=2,choices=range(1,9))
    parser.add_argument('--target',choices=('both','ps4','ps5'),default='both',
                        help='Build one frozen component first; store verification still requires both')
    args=parser.parse_args()
    if args.build_root:
        assert args.build_root.is_absolute(), 'Build root must be absolute'
    if args.ps4_symbols_dir:
        assert args.ps4_symbols_dir.is_absolute()
        args.ps4_symbols_dir.mkdir(parents=True, exist_ok=args.resume)
    if args.output:
        assert args.output.is_absolute()
        OUT=args.output
    if args.resume:
        frozen=json.loads((OUT/'source-before.json').read_text())
        assert frozen==inputs(),'Refuse to resume with changed native source'
    else:
        OUT.mkdir(parents=True,exist_ok=False)
        frozen=inputs();(OUT/'source-before.json').write_text(json.dumps(frozen,indent=2))
    if args.resume:
        media = load_reference(OUT)
        assert Path(media['referenceRoot']).resolve() == args.reference_proof_dir.resolve(), 'Accepted reference changed'
    else:
        media = capture_reference(args.reference_proof_dir)
        (OUT/PROFILE_NAME).write_text(json.dumps(media,indent=2))
    for name,target in [('android-arm64-release','lsx4_executor_android'),
                        ('android-arm64-ps5both','lsx4_executor_ps5_android')]:
        if args.target!='both' and (args.target=='ps5')!=(target=='lsx4_executor_ps5_android'):
            continue
        build=(args.build_root or ROOT/'build')/name
        verification=OUT/(name+'-verification.json')
        if args.resume and verification.exists():
            recorded=json.loads(verification.read_text())
            assert sha(Path(recorded['artifact']))==recorded['sha256']
            assert artifact_hash(Path(recorded.get('originalPath',str(build/('lib'+target+'.so')))))==recorded['originalSha256']
            verify_media_target(OUT,'lib'+target+'.so',recorded,media)
            print('Already compiled and unchanged:',target,flush=True)
            continue


        run([CMAKE,'-S',ROOT,'-B',build,'-DANDROID_STL=c++_static',
             '-DCMAKE_ANDROID_STL_TYPE=c++_static',
             '-DLSX4_ANDROID_FFMPEG_ROOT='+Path(media['ffmpegRoot']).as_posix(),
             '-DCMAKE_C_FLAGS=-march=armv8-a -fno-emulated-tls',
             '-DCMAKE_CXX_FLAGS=-march=armv8-a -fno-emulated-tls','-DCMAKE_EXPORT_COMPILE_COMMANDS=ON'],
            name+'-configure.log')
        run([sys.executable,ROOT/'tools/check_android_host_isa.py','--build-dir',build],name+'-isa.log')
        recipe=(build/'build.ninja').read_text()
        stem='lib'+target+'.so'
        match=re.search(r'^build (?P<output>[^\n]+?): CXX_SHARED_LIBRARY_LINKER__'+re.escape(target)+r'_.*?(?=\n\n)',recipe,re.M|re.S)
        assert match,stem
        target_file=re.search(r'^  TARGET_FILE = (.+)$',match[0],re.M)[1]
        original=Path(target_file)
        if not original.is_absolute():original=build/original
        before=artifact_hash(original)
        additional=build/stem
        additional_hash=sha(additional) if additional.exists() else None
        artifact=OUT/stem;escaped=artifact.as_posix().replace(':','$:')
        symbols = ((args.ps4_symbols_dir / (stem + '.symbols'))
                   if args.ps4_symbols_dir and target == 'lsx4_executor_android'
                   else Path(str(artifact) + '.symbols'))
        block=match[0].replace('build '+match['output']+':','build '+escaped+':',1)
        block=re.sub(r'  TARGET_FILE = .*','  TARGET_FILE = '+artifact.as_posix(),block)
        block=block.replace('  LINK_FLAGS = ','  LINK_FLAGS = -Wl,--threads=2 ',1)


        block=block.replace(str(original),str(artifact)).replace(original.as_posix(),artifact.as_posix())
        if symbols != Path(str(artifact) + '.symbols'):
            assert not symbols.exists(), 'Never replace an existing symbol artifact'
            block=block.replace(artifact.as_posix()+'.symbols',symbols.as_posix())
        recipe=recipe[:match.start()]+block+recipe[match.end():]
        manifest=OUT/(name+'.ninja');manifest.write_text(recipe)
        if target == 'lsx4_executor_ps5_android':
            run([sys.executable, ROOT/'tools/check_ps5_resident_build_profile.py',
                 '--recipe', manifest], name+'-resident-profile.log')
        if args.resume and artifact.exists():



            assert artifact.resolve() not in (original.resolve(), additional.resolve())
            os.utime(artifact, (1, 1))
        run([NINJA,'-C',build,'-f',manifest,'-j',str(args.jobs),artifact.as_posix()],name+'-build.log')
        assert artifact_hash(original)==before,'Canonical core changed'
        assert additional_hash is None or sha(additional)==additional_hash,'Build-folder core changed'
        assert frozen==inputs(),'Native source changed during build'
        if not symbols.exists():
            shutil.copyfile(artifact,symbols)
            strip=SDK/'ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin/llvm-strip.exe'
            run([strip,'--strip-unneeded',artifact],name+'-strip.log')
        data=artifact.read_bytes()
        assert len(data)>1024*1024 and data[:6]==b'\x7fELF\x02\x01','Incomplete Android ELF'
        assert int.from_bytes(data[18:20],'little')==183,'Not AArch64'
        verification.write_text(json.dumps(dict(
            artifact=str(artifact),sha256=sha(artifact),originalSha256=before,
            originalPath=str(original),
            symbolsPath=str(symbols),symbolsSha256=sha(symbols),
            originalUnchanged=True,sourceFreeze=True,sourceFiles=len(frozen),
            installed=False,acceptedForStore=False),indent=2))
        verify_media_target(OUT,stem,json.loads(verification.read_text()),load_reference(OUT))
    print('Crash-fix native compilation complete; no APK packaged or installed.',flush=True)


if __name__=='__main__':main()
