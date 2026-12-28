"""Restore S17 private FEX sources from an exact accepted pre-S17 source snapshot.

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

EXPECTED={'build/l65/fex-source/FEXCore/Source/Interface/Core/Frontend.cpp': ('2bcbdb5eba3bcf305b1eb2a48fd9620e7f3ad7c240eda3ff48579edb8a10c768', '965ab061d9af671ae4d6ac42b1871da5334f97a196207c23c7513564dc2c61c0')}
PATCH_SHA='a5210e8d48868b9fb3059c1ad1f980e7544377c9c5a7de6d6e1409a5feb878a6'
PATCH_NAME='s17-cached-multiblock-tail.patch'

def sha(data):return hashlib.sha256(data).hexdigest()

def read_patch(path):
    data=path.read_bytes()
    if sha(data)!=PATCH_SHA:raise ValueError('S17 patch SHA mismatch')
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
    if files.keys()!=EXPECTED.keys():raise ValueError('Incomplete S17 patch')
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
    temp=path.with_name(path.name+'.s17-'+uuid.uuid4().hex+'.tmp')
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
    receipt=backup/'s17-apply-receipt.json'
    for row in rows:
        if row['state']=='already-applied':continue
        if sha(row['path'].read_bytes())!=sha(row['before']):raise ValueError('Source changed after preflight')
        atomic_write(row['path'],row['target'])
    checked=inspect(root,read_patch(Path(__file__).with_name(PATCH_NAME)))
    if any(r['state']!='already-applied' for r in checked):raise ValueError('Final verification incomplete')
    atomic_write(receipt,json.dumps(dict(root=str(root),patchSha256=PATCH_SHA,files=[dict(relative=r['relative'],sha256=sha(r['target'])) for r in checked]),indent=2).encode())
    print('S17 applied and verified. Rebuild the matched FEX runtime before use.')

if __name__=='__main__':main()
