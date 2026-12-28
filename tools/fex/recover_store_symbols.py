"""Recover debug sections from retained objects, prove old loaded code identity."""
from pathlib import Path
import hashlib
import json
import re
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[2]
OLD=Path('C:/Users/Litesav/AppData/Local/Temp/lsx4-store-readiness-20261027/fex2')
OUT=Path('C:/Users/Litesav/AppData/Local/Temp/lsx4-play-crash-symbols-20261031/fex')
WORK=ROOT.parent/'tlou-gold-vivo-20261006/gold-play-preparation-20261021/current-fex/.fex-2608-build/android-api26-arm64'
SDK=Path('C:/Users/Litesav/AppData/Local/Android/Sdk')


def sections(path):

    import struct
    data=path.read_bytes();assert data[:6]==b'\x7fELF\x02\x01'
    offset=struct.unpack_from('<Q',data,40)[0]
    size,count,index=struct.unpack_from('<HHH',data,58)
    headers=[struct.unpack_from('<IIQQQQIIQQ',data,offset+i*size) for i in range(count)]
    names=headers[index];strings=data[names[4]:names[4]+names[5]]
    result={}
    for h in headers:
        name=strings[h[0]:].split(b'\0',1)[0].decode()
        if h[2]&2 and name!='.note.gnu.build-id':
            contents=b'' if h[1]==8 else data[h[4]:h[4]+h[5]]
            result[name]=(h[3],h[5],hashlib.sha256(contents).hexdigest())
    return result


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    original=OLD/'libFEXCore.so.linked'
    before=hashlib.sha256(original.read_bytes()).hexdigest()
    recipe=(OLD/'core.ninja').read_text()
    target=OUT/'libFEXCore.so.symbols'
    recipe=recipe.replace(original.as_posix().replace(':','$:'),target.as_posix().replace(':','$:'))
    recipe=recipe.replace(original.as_posix(),target.as_posix())
    assert '-Xlinker --strip-all' in recipe
    recipe=recipe.replace('-Xlinker --strip-all','')
    manifest=OUT/'symbols.ninja';manifest.write_text(recipe)
    with (OUT/'link.log').open('w') as log:
        subprocess.run([str(SDK/'cmake/3.22.1/bin/ninja.exe'),'-C',str(WORK),'-f',str(manifest),
                        '-j','2',target.as_posix()],check=True,stdout=log,stderr=subprocess.STDOUT)
    assert hashlib.sha256(original.read_bytes()).hexdigest()==before
    old_sections=sections(original);recovered=sections(target)
    assert old_sections==recovered,'Symbols cannot be used: loaded bytes or VMAs differ'
    (OUT/'loaded-section-proof.json').write_text(json.dumps(dict(
        original=str(original),originalSha256=before,recovered=str(target),
        recoveredSha256=hashlib.sha256(target.read_bytes()).hexdigest(),
        allLoadedSectionsExceptBuildIdIdentical=True,sections=old_sections),indent=2))
    print('PASS exact loaded sections and VMAs; original unchanged')


if __name__=='__main__':main()
