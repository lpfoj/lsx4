"""Rebuild the exact store FEX with only the reviewed VA-probe translation unit."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import argparse
from tools.fex.prepare_android_host_va_overlay import prepare

ROOT = Path(__file__).resolve().parents[2]
OLD = Path('C:/Users/Litesav/AppData/Local/Temp/lsx4-store-readiness-20261027/fex2')
OUT = Path('C:/Users/Litesav/AppData/Local/Temp/lsx4-play-crash-fixes-20261031/fex')
WORK = ROOT.parent/'tlou-gold-vivo-20261006/gold-play-preparation-20261021/current-fex/.fex-2608-build/android-api26-arm64'
SDK = Path('C:/Users/Litesav/AppData/Local/Android/Sdk')
BIN = SDK/'ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin'
sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
esc = lambda path: str(path).replace('\\','/').replace(':','$:')


def main():
    global OUT
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--with-tsc-fix',action='store_true')
    parser.add_argument('--output',type=Path)
    args=parser.parse_args()
    if args.with_tsc_fix:
        OUT=OUT.with_name('fex-v2')
    if args.output:
        assert args.output.is_absolute()
        OUT=args.output
    manifest = json.loads((OLD/'manifest.json').read_text())
    for artifact in manifest['artifacts'].values():
        assert sha(Path(artifact['path'])) == artifact['sha256']
    source = Path(next(s['root'] for s in manifest['sources'] if s['name']=='fex'))
    original = source/'FEXCore/Source/Utils/Allocator.cpp'
    original_sha = sha(original)
    overlay = prepare(source,OUT/'overlay')
    recipe = (OLD/'core.ninja').read_text()
    old_object='FEXCore/Source/CMakeFiles/FEXCore_Base.dir/Utils/Allocator.cpp.o'
    assert recipe.count(old_object)>=2
    recipe=recipe.replace(old_object,esc(OUT/'Allocator.cpp.o'))
    recipe=recipe.replace(esc(original),esc(overlay))
    assert esc(overlay) in recipe
    extra_source=None
    if args.with_tsc_fix:
        relative=Path('FEXCore/Source/Interface/Core/OpcodeDispatcher.cpp')
        extra_source=source/relative
        extra_target=OUT/'overlay'/relative
        extra_target.parent.mkdir(parents=True,exist_ok=True)
        extra_target.write_bytes(extra_source.read_bytes())
        patch=ROOT/'tools/fex/patches/android-tsc-division-results.patch'
        for check in (['--check'],[]):
            subprocess.run(['git','apply',*check,str(patch)],cwd=OUT/'overlay',check=True,capture_output=True)
        old_opcode='FEXCore/Source/CMakeFiles/FEXCore_object.dir/Interface/Core/OpcodeDispatcher.cpp.o'
        assert recipe.count(old_opcode)>=2
        recipe=recipe.replace(old_opcode,esc(OUT/'OpcodeDispatcher.cpp.o'))
        recipe=recipe.replace(esc(extra_source),esc(extra_target))
        assert esc(extra_target) in recipe
        extra_before=sha(extra_source)
    recipe=recipe.replace('FEXCore/Source/libFEXCore_Base.a',esc(OUT/'libFEXCore_Base.a'))
    recipe=recipe.replace('TARGET_FILE = FEXCore\\Source\\libFEXCore_Base.a',
                          'TARGET_FILE = '+(OUT/'libFEXCore_Base.a').as_posix())
    linked=OUT/'libFEXCore.so.linked'
    recipe=recipe.replace(esc(OLD/'libFEXCore.so.linked'),esc(linked))
    recipe=recipe.replace((OLD/'libFEXCore.so.linked').as_posix(),linked.as_posix())
    (OUT/'candidate.ninja').write_text(recipe)
    with (OUT/'build.log').open('w') as log:
        subprocess.run([str(SDK/'cmake/3.22.1/bin/ninja.exe'),'-C',str(WORK),'-f',
                        str(OUT/'candidate.ninja'),'-j','2',linked.as_posix()],check=True,stdout=log,stderr=subprocess.STDOUT)
    subprocess.run([str(BIN/'llvm-strip.exe'),'--strip-unneeded','-o',str(OUT/'libFEXCore.so'),str(linked)],check=True)
    assert sha(original)==original_sha
    assert extra_source is None or sha(extra_source)==extra_before

    before = {name: artifact['sha256'] for name,artifact in manifest['artifacts'].items()}
    assert all(sha(Path(artifact['path']))==artifact['sha256'] for artifact in manifest['artifacts'].values())
    receipt=dict(originalSourceUnchanged=True,originalStoreArtifactsUnchanged=True,
                 originalArtifacts=before,sourceSha256=original_sha,
                 patchedSourceSha256=sha(overlay),overlayReceiptSha256=sha(OUT/'overlay/host-va-overlay.json'),
                 hostVaPatchSha256=sha(ROOT/'tools/fex/patches/android-host-va-exact-probe.patch'),
                 tscPatchSha256=sha(patch) if extra_source else None,
                 coreSha256=sha(OUT/'libFEXCore.so'),candidateRecipeSha256=sha(OUT/'candidate.ninja'),
                 physicalDeviceTested=False,acceptedForStore=False)
    (OUT/'verification.json').write_text(json.dumps(receipt,indent=2))
    print(json.dumps(receipt,indent=2))


if __name__=='__main__':main()
