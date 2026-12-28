"""Discard only generated old PS5 compiler objects; preserve final/symbol cores."""
from pathlib import Path
import hashlib
import json
import sys

ROOT=Path(r'C:/Users/Litesav/AppData/Local/Temp')
RECEIPT=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b/cleanup-r73-r89-objects.json')

def digest(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def main(versions=(73,75,76,78,79,80,81,83,84,85,86,87,88,89)):
    assert versions in ((73,75,76,78,79,80,81,83,84,85,86,87,88,89),(90,91))
    assert sys.argv[1:]==['--delete-generated'] and not RECEIPT.exists()
    root=ROOT.resolve(strict=True);rows=[];retained=[]
    for version in versions:
        directory=ROOT/('lsx4-sons-r'+str(version)+'-20261028')
        assert not directory.is_symlink() and directory.resolve(strict=True).parent==root
        proof=json.loads((directory/'verification.json').read_text())
        final=directory/'liblsx4_executor_ps5_android.so'
        linked=directory/'liblsx4_executor_ps5_android.so.linked'
        assert proof['sourceFreeze'] and not proof['apkBuilt'] and not proof['ps4BuiltOrReplaced']
        assert digest(final)==proof['ps5'] and digest(linked)==proof['linkedSha256']
        assert json.loads((directory/'source-inputs-before.json').read_text())==json.loads((directory/'source-inputs-after.json').read_text())
        manifest=(directory/'candidate.ninja').read_text()
        retained.append(dict(final=str(final),sha256=proof['ps5'],symbols=str(linked),linkedSha256=proof['linkedSha256']))
        for filename in ('runtime_api.ps5.o','vulkan_presenter.ps5.o','gen5_compute_recompiler.ps5.o'):
            path=directory/filename
            assert not path.is_symlink() and path.resolve(strict=True).parent==directory.resolve()
            assert path.as_posix().replace(':','$:') in manifest
            with path.open('rb') as stream:header=stream.read(20)
            assert header[:6]==b'\x7fELF\x02\x01' and int.from_bytes(header[16:18],'little')==1
            assert int.from_bytes(header[18:20],'little')==183,'Not a generated AArch64 relocatable object'
            rows.append(dict(path=str(path),sha256=digest(path),bytes=path.stat().st_size))
    # All exact targets validated before any removal. R82 attribution objects,

    for row in rows:
        path=Path(row['path']);assert path.resolve(strict=True).parent.parent==root
        assert digest(path)==row['sha256']
    result=dict(authorized='Human: remove intermediate files yourself',retained=retained,removed=[],freedBytes=0)
    for row in rows:
        path=Path(row['path']);assert digest(path)==row['sha256'];path.unlink()
        result['removed'].append(row);result['freedBytes']+=row['bytes']
    with RECEIPT.open('x') as stream:json.dump(result,stream,indent=2)
    print(json.dumps(dict(freedBytes=result['freedBytes'],objects=len(rows),receipt=str(RECEIPT))))

if __name__=='__main__':main()
