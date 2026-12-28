"""Restore S15 private FEX sources from an exact S14 source snapshot.

Default verifies and computes candidate bytes only. --apply requires an explicit
backup directory and the goldoptimized branch; mismatched inputs never apply.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import uuid
from pathlib import Path

EXPECTED={'build/l65/fex-source/FEXCore/Source/Interface/Core/CPUBackend.h': ('9ef312b6e1e787be0d7a358c86c7843f9da01b063acab01b0dfc7fac655e5cf8', '23ab46ce67be5cd1f79fabb547fe966410c93995b6e7e135bd0558cd3a73b00c'), 'build/l65/fex-source/FEXCore/Source/Interface/Core/CPUBackend.cpp': ('f897e4774ed99b87525aee3e65527fc81abe443e6a953c1544a1e26f27b10c3c', '39832f11bdba777bf8dab61281785d84f456b559b11debf41621d648e9119b51'), 'build/l65/adapter-source/src/fex_context_bridge.cpp': ('17cb3af9a3a8bf7558952c4e76e2cb30c249d629f42bb0fd81e6b092197de263', 'f0a241904fae9a88f625160e429f83f8ac3f33307d46763029aa49e41ffc8e2d')}
PATCH_SHA='dd0b4ab83fb24f319a8c22db1b60a804f69ba6c3d39a314942b557af4774de5d'
PATCH_NAME='s15-root-callback-retention.patch'

def sha(data):return hashlib.sha256(data).hexdigest()

def read_patch(path):
    data=path.read_bytes()
    if sha(data)!=PATCH_SHA:raise ValueError('S15 patch SHA mismatch')
    lines=data.decode().splitlines(keepends=True);files={};i=0
    while i<len(lines):
        if not lines[i].startswith('--- a/'):raise ValueError('Unexpected patch header')
        rel=lines[i][6:].rstrip('\n');i+=1
        if rel not in EXPECTED or rel in files:raise ValueError('Unexpected patch path')
        if lines[i]!='+++ b/'+rel+'\n':raise ValueError('Renames/additions are not permitted')
        i+=1;hunks=[]
        while i<len(lines) and not lines[i].startswith('--- a/'):
            m=re.fullmatch(r'@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@[^\n]*\n',lines[i])
            if not m:raise ValueError('Unexpected hunk')
            start=int(m[1]);old_count=int(m[2] or 1);new_count=int(m[4] or 1);i+=1;old=[];new=[]
            while i<len(lines) and not lines[i].startswith(('@@ ','--- a/')):
                kind=lines[i][:1]
                if kind not in ' +-':raise ValueError('Unsupported patch line')
                if kind in ' -':old.append(lines[i][1:])
                if kind in ' +':new.append(lines[i][1:])
                i+=1
            if len(old)!=old_count or len(new)!=new_count:raise ValueError('Hunk count mismatch')
            hunks.append((start,old,new))
        files[rel]=hunks
    if files.keys()!=EXPECTED.keys():raise ValueError('Incomplete S15 patch')
    return files

def patched(source,hunks):
    old=source.decode().replace('\r\n','\n').splitlines(keepends=True);out=[];cursor=0
    for line,removed,added in hunks:
        offset=line-1
        if offset<cursor or old[offset:offset+len(removed)]!=removed:raise ValueError('Exact hunk context mismatch')
        out.extend(old[cursor:offset]);out.extend(added);cursor=offset+len(removed)
    out.extend(old[cursor:]);return ''.join(out).encode()

def inspect(root,patches):
    results=[]
    for rel,(before,after) in EXPECTED.items():
        source=root/rel
        if source.is_symlink() or source.resolve()!=source.absolute():raise ValueError('Noncanonical source path: '+rel)
        data=source.read_bytes();digest=sha(data)
        if digest==after:target=data;state='already-applied'
        elif digest==before:target=patched(data,patches[rel]);state='ready'
        else:raise ValueError('Source SHA mismatch: '+rel+' actual='+digest)
        if sha(target)!=after:raise ValueError('Candidate SHA mismatch: '+rel)
        results.append(dict(relative=rel,path=source,before=data,target=target,state=state))
    return results

def atomic_write(path,data):
    temp=path.with_name(path.name+'.s15-'+uuid.uuid4().hex+'.tmp')
    try:
        with temp.open('xb') as f:f.write(data);f.flush();os.fsync(f.fileno())
        if sha(temp.read_bytes())!=sha(data):raise ValueError('Temporary file verification failed')
        os.replace(temp,path)
    finally:
        if temp.exists():temp.unlink()

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[3])
    parser.add_argument('--apply',action='store_true');parser.add_argument('--backup-dir',type=Path)
    args=parser.parse_args();root=args.root.resolve()
    rows=inspect(root,read_patch(Path(__file__).with_name(PATCH_NAME)))
    print(json.dumps([dict(relative=r['relative'],state=r['state'],candidateSha256=sha(r['target'])) for r in rows],indent=2))
    if not args.apply:return
    if args.backup_dir is None:raise ValueError('--apply requires --backup-dir')
    branch=subprocess.run(['git','branch','--show-current'],cwd=root,check=True,capture_output=True,text=True).stdout.strip()
    if branch!='goldoptimized':raise ValueError('Only goldoptimized may be changed')
    backup=args.backup_dir.resolve()
    if backup==root or root in backup.parents:raise ValueError('Backup must be outside the source checkout')
    backup.mkdir(parents=True,exist_ok=True)

    for row in rows:
        if row['state']=='already-applied':continue
        dest=backup/row['relative'];dest.parent.mkdir(parents=True,exist_ok=True)
        if dest.is_symlink() or dest.resolve()!=dest.absolute():raise ValueError('Noncanonical backup path')
        if dest.exists():
            if sha(dest.read_bytes())!=sha(row['before']):raise ValueError('Backup already exists with different bytes')
        else:atomic_write(dest,row['before'])
    receipt=backup/'s15-apply-receipt.json'
    for row in rows:
        if row['state']=='already-applied':continue
        if sha(row['path'].read_bytes())!=sha(row['before']):raise ValueError('Source changed after preflight')
        atomic_write(row['path'],row['target'])
    checked=inspect(root,read_patch(Path(__file__).with_name(PATCH_NAME)))
    if any(r['state']!='already-applied' for r in checked):raise ValueError('Final verification incomplete')
    atomic_write(receipt,json.dumps(dict(root=str(root),patchSha256=PATCH_SHA,files=[dict(relative=r['relative'],sha256=sha(r['target'])) for r in checked]),indent=2).encode())
    print('S15 applied and verified. Rebuild matched FEXCore + bridge before use.')

if __name__=='__main__':main()
