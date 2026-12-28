"""Same R82 machine code, optional line tables for diagnosis, NEVER deployed.

No source or optimization changes. Reject attribution unless all executable
sections and every defined function address/size match the exact original ELF.
"""
import hashlib,json,re,struct,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
CANDIDATE=Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-sons-r82-20261028')
OUT=Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030/R82-line-symbolsv2')
BUILD=ROOT/'build/android-arm64-ps5both'
NINJA=Path(r'C:/Users/Litesav/AppData/Local/Android/Sdk/cmake/3.22.1/bin/ninja.exe')
NM=Path(r'C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin/llvm-nm.exe')

def executable_sections(path):
    raw=path.read_bytes();assert raw[:6]==b'\x7fELF\x02\x01'
    at=struct.unpack_from('<Q',raw,40)[0];step,count,names=struct.unpack_from('<HHH',raw,58)
    headers=[struct.unpack_from('<IIQQQQIIQQ',raw,at+i*step) for i in range(count)]
    strings=raw[headers[names][4]:headers[names][4]+headers[names][5]]
    return {strings[h[0]:].split(b'\0',1)[0].decode():dict(address=h[3],bytes=h[5],
        sha256=hashlib.sha256(raw[h[4]:h[4]+h[5]]).hexdigest()) for h in headers if h[2]&4}

def functions(path):
    text=subprocess.check_output([str(NM),'-anS',str(path)],text=True)
    return sorted(re.findall(r'^([0-9a-f]+) ([0-9a-f]+) [tT] (.+)$',text,re.M))

def allocated_sections(path):
    raw=path.read_bytes();assert raw[:6]==b'\x7fELF\x02\x01'
    at=struct.unpack_from('<Q',raw,40)[0];step,count,names=struct.unpack_from('<HHH',raw,58)
    headers=[struct.unpack_from('<IIQQQQIIQQ',raw,at+i*step) for i in range(count)]
    strings=raw[headers[names][4]:headers[names][4]+headers[names][5]]
    result={}
    for h in headers:
        name=strings[h[0]:].split(b'\0',1)[0].decode()
        if h[2]&2 and name!='.note.gnu.build-id':
            result[name]=dict(address=h[3],bytes=h[5],type=h[1],
                sha256=hashlib.sha256(b'' if h[1]==8 else raw[h[4]:h[4]+h[5]]).hexdigest())
    return result


def defined_symbols(path):
    text=subprocess.check_output([str(NM),'-anS','--defined-only',str(path)],text=True)
    return sorted(text.splitlines())


def main():
    OUT.mkdir(exist_ok=False)
    object_root=globals().get('OBJECT_OUT',OUT)
    inputs=json.loads((CANDIDATE/'source-inputs-after.json').read_text())
    for name,digest in inputs.items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name
    source=(CANDIDATE/'candidate.ninja').read_text()
    for name in ('runtime_api','vulkan_presenter','gen5_compute_recompiler'):
        original=(CANDIDATE/(name+'.ps5.o')).as_posix().replace(':','$:')
        replacement=(object_root/(name+'.ps5.o')).as_posix().replace(':','$:')
        assert source.count(original)==2
        source=source.replace(original,replacement)
        match=re.search(r'^build '+re.escape(replacement)+r':.*?(?=\n\n)',source,re.M|re.S)
        assert match and match[0].count(' -g0')==1
        source=source[:match.start()]+match[0].replace(' -g0',' -gline-tables-only')+source[match.end():]
    assert source.count('-Wl,--strip-debug,--threads=1,--thinlto-jobs=1')==1
    source=source.replace('-Wl,--strip-debug,--threads=1,--thinlto-jobs=1','-Wl,--threads=1,--thinlto-jobs=1')
    if 'LINK_CACHE' in globals():
        old_cache='C:/Users/Litesav/AppData/Local/Temp/lsx4-sons-r78-20261028/thinlto-cache'
        assert source.count(old_cache)==1
        source=source.replace(old_cache,LINK_CACHE.as_posix())
    old=(CANDIDATE/'liblsx4_executor_ps5_android.so.linked').as_posix()
    linked=globals().get('LINKED_OUT',OUT/'liblsx4_executor_ps5_android.so.linked')
    assert source.count(old.replace(':','$:'))==1 and source.count(old)==1
    source=source.replace(old.replace(':','$:'),linked.as_posix().replace(':','$:')).replace(old,linked.as_posix())
    manifest=OUT/'symbols.ninja';manifest.write_text(source)
    with (OUT/'build.log').open('xb') as log:
        result=subprocess.run([str(NINJA),'-C',str(BUILD),'-f',str(manifest),'-j','2',str(linked)],stdout=log,stderr=subprocess.STDOUT)
    assert result.returncode==0,'Inspect symbols-only build.log'
    for name,digest in inputs.items():assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name
    original=CANDIDATE/'liblsx4_executor_ps5_android.so.linked'
    expected=json.loads((CANDIDATE/'verification.json').read_text())
    assert hashlib.sha256(original.read_bytes()).hexdigest()==expected['linkedSha256']
    old_code,new_code=executable_sections(original),executable_sections(linked)
    allocated_match=allocated_sections(original)==allocated_sections(linked)
    symbols_match=defined_symbols(original)==defined_symbols(linked)
    identical=old_code==new_code and functions(original)==functions(linked) and allocated_match and symbols_match
    receipt=dict(sourceFreeze=True,inputs=len(inputs),originalLinkedSha256=expected['linkedSha256'],
        symbolsSha256=hashlib.sha256(linked.read_bytes()).hexdigest(),symbolsPath=str(linked),executableSectionsOriginal=old_code,
        executableSectionsSymbols=new_code,allFunctionAddressesAndSizesMatch=functions(original)==functions(linked),
        allAllocatedSectionsExceptBuildIdMatch=allocated_match,allDefinedSymbolsMatch=symbols_match,
        attributionAllowed=identical,deployed=False,apkBuilt=False)
    (OUT/'verification.json').write_text(json.dumps(receipt,indent=2))
    print(json.dumps(dict(path=str(OUT),attributionAllowed=identical,deployed=False)))
    assert identical,'MACHINE CODE differs: DO NOT use these addresses for original samples.'
if __name__=='__main__':main()
