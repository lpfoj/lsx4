"""Bind crash-fix builds to the accepted media dependencies and codec coverage."""
from pathlib import Path
import hashlib
import json
import re
import struct

PROFILE_NAME='media-reference.json'
ARCHIVES=('avformat','avcodec','swscale','avutil','avfilter','swresample')
TARGETS=(('android-arm64-release','liblsx4_executor_android.so'),
         ('android-arm64-ps5both','liblsx4_executor_ps5_android.so'))

def sha(path):
    with Path(path).open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def elf_media(path):
    data=Path(path).read_bytes()
    if data[:6]!=b'\x7fELF\x02\x01' or len(data)<64 or struct.unpack_from('<H',data,18)[0]!=183:
        raise RuntimeError('Media profile requires an AArch64 ELF: '+str(path))
    offset=struct.unpack_from('<Q',data,40)[0]
    stride,count=struct.unpack_from('<HH',data,58)
    if stride<64 or not 0<count<4096 or offset+stride*count>len(data):raise RuntimeError('Invalid ELF section table')
    headers=[struct.unpack_from('<IIQQQQIIQQ',data,offset+i*stride) for i in range(count)]
    for h in headers:
        if h[1]!=8 and h[4]+h[5]>len(data):raise RuntimeError('ELF section exceeds file')
    codecs=set();ids=[]
    for h in headers:
        if h[1]==2:
            if h[6]>=count or h[9]<24 or h[5]%h[9]:raise RuntimeError('Invalid ELF symbols')
            strings=headers[h[6]];table=data[strings[4]:strings[4]+strings[5]]
            for pos in range(h[4],h[4]+h[5],h[9]):
                name,info,_,_,_,_=struct.unpack_from('<IBBHQQ',data,pos)
                if not name or (info&15)!=1:continue
                if name>=len(table):raise RuntimeError('Invalid symbol name')
                end=table.find(b'\0',name)
                if end<0:raise RuntimeError('Unterminated symbol name')
                value=table[name:end].decode(errors='replace')
                if re.fullmatch(r'ff_[A-Za-z0-9_]+_(?:decoder|encoder)',value):codecs.add(value)
        elif h[1]==7:
            pos=h[4];end=pos+h[5]
            while pos+12<=end:
                ns,ds,kind=struct.unpack_from('<III',data,pos);pos+=12
                if pos+((ns+3)&~3)+((ds+3)&~3)>end:raise RuntimeError('Invalid ELF note')
                name=data[pos:pos+ns].rstrip(b'\0');pos+=(ns+3)&~3
                value=data[pos:pos+ds];pos+=(ds+3)&~3
                if name==b'GNU' and kind==3:ids.append(value.hex())
    if len(ids)!=1:raise RuntimeError('Media profile requires one ELF build ID: '+str(path))
    return codecs,ids[0]

def recipe_media_root(text,name):
    target=name.removeprefix('lib').removesuffix('.so')
    block=re.search(r'^build [^\n]+: CXX_SHARED_LIBRARY_LINKER__'+re.escape(target)+r'_.*?(?=\n\n|\Z)',text,re.M|re.S)
    line=re.search(r'^  LINK_LIBRARIES = (.*)$',block[0],re.M) if block else None
    match=re.search(r'"([^"\n]*[/\\]libavcodec\.a)"|([^\s"\n]*[/\\]libavcodec\.a)',line[1]) if line else None
    if not match:raise RuntimeError('Recorded media link dependency missing: '+name)
    prefix=Path(match[1] or match[2]).parent.parent
    needle=prefix.as_posix()+'/include'
    if not any(needle in s.replace('\\','/') for s in text.splitlines() if s.startswith('  INCLUDES =')):
        raise RuntimeError('Recorded media headers differ from linked media dependency: '+name)
    return prefix

def capture_reference(reference):
    reference=Path(reference).absolute();roots=[];files={};targets={}
    for build,name in TARGETS:
        recipe=reference/(build+'.ninja');roots.append(recipe_media_root(recipe.read_text(),name))
        artifact=reference/name;symbols=reference/(name+'.symbols')
        if not symbols.is_file():


            receipt_path=reference/(build+'-verification.json')
            receipt=json.loads(receipt_path.read_text())
            symbols=Path(receipt['symbolsPath'])
            if (not symbols.is_absolute() or not symbols.is_file() or
                Path(receipt['artifact']).resolve()!=artifact.resolve() or
                not receipt.get('sourceFreeze') or
                sha(artifact)!=receipt['sha256'] or
                sha(symbols)!=receipt['symbolsSha256']):
                raise RuntimeError('Accepted external media symbol receipt mismatch: '+name)
        codecs,identity=elf_media(symbols)
        if not codecs or elf_media(artifact)[1]!=identity:raise RuntimeError('Accepted media symbols do not match core: '+name)
        for p in (recipe,artifact,symbols):files[str(p)]=sha(p)
        targets[name]={'codecs':sorted(codecs),'buildId':identity}
    if roots[0]!=roots[1]:raise RuntimeError('Accepted game cores use different media dependencies')
    prefix=roots[0]
    for name in ARCHIVES:
        p=prefix/'lib'/('lib'+name+'.a');files[str(p)]=sha(p)
    headers=sorted(p for p in (prefix/'include').rglob('*') if p.is_file())
    if not headers:raise RuntimeError('Accepted media headers missing')
    for p in headers:files[str(p)]=sha(p)
    return {'schema':'lsx4.native-media-profile.v1','referenceRoot':str(reference),
            'ffmpegRoot':str(prefix),'files':files,'targets':targets}

def load_reference(directory):
    path=Path(directory)/PROFILE_NAME
    if not path.is_file():raise RuntimeError('Accepted media profile missing from native candidate')
    profile=json.loads(path.read_text())
    if profile.get('schema')!='lsx4.native-media-profile.v1' or not profile.get('files'):
        raise RuntimeError('Invalid accepted media profile')
    for name,expected in profile['files'].items():
        if not Path(name).is_file() or sha(name)!=expected:
            raise RuntimeError('Accepted media dependency changed: '+name)
    return profile

def verify_target(directory,name,receipt,profile):
    directory=Path(directory);build=dict((n,b) for b,n in TARGETS)[name]
    actual_root=recipe_media_root((directory/(build+'.ninja')).read_text(),name)
    if actual_root!=Path(profile['ffmpegRoot']):raise RuntimeError('Native media dependency differs from accepted profile: '+name)
    symbols=Path(receipt['symbolsPath'])
    if sha(symbols)!=receipt['symbolsSha256']:raise RuntimeError('Native media symbol receipt changed: '+name)
    codecs,identity=elf_media(symbols)
    if elf_media(directory/name)[1]!=identity:raise RuntimeError('Native media symbols do not match packaged core: '+name)
    missing=set(profile['targets'][name]['codecs'])-codecs
    if missing:raise RuntimeError('Previously supported media codecs missing from '+name+': '+', '.join(sorted(missing)[:10]))
    return len(codecs)
