"""Remove only four authorized, byte-verified duplicate unsigned APK payloads."""
import hashlib
import json
from pathlib import Path
import sys
import zipfile

ROOT=Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-driver-catalog-20261027')
RECEIPT=Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030/cleanup-ui8-ui9.json')


def digest(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def payload(path):
    with zipfile.ZipFile(path) as archive:
        names=[n.filename for n in archive.infolist() if not n.is_dir() and not n.filename.startswith('META-INF/')]
        assert len(names)==len(set(names)) and len(names)>200
        return {n:hashlib.sha256(archive.read(n)).hexdigest() for n in names}


def main():
    assert sys.argv[1:]==['--delete-verified']
    assert not RECEIPT.exists()
    resolved_root=ROOT.resolve(strict=True)
    receipt=dict(retained=[],removed=[],authorized='Human: remove intermediate files yourself')
    candidates=[]
    for version in (8,9):
        directory=ROOT/('APK-ui-alignment'+str(version))
        assert not directory.is_symlink() and directory.resolve(strict=True).parent==resolved_root
        final=directory/('LSX4-0.1.9-ui-alignment'+str(version)+'-private.apk')
        assert final.resolve(strict=True).parent==directory.resolve() and not final.is_symlink()
        expected=payload(final)
        final_hash=digest(final)
        receipt['retained'].append(dict(path=str(final),sha256=final_hash,payloadEntries=len(expected)))
        for name in ('aligned.apk','unsigned.apk'):
            path=directory/name
            assert path.name in ('aligned.apk','unsigned.apk') and not path.is_symlink()
            assert path.resolve(strict=True).parent==directory.resolve()
            assert payload(path)==expected,'Payload differs: preserve this intermediate'
            candidates.append((path,digest(path),path.stat().st_size,final,final_hash))


    for path,sha,size,final,final_sha in candidates:
        assert path.resolve(strict=True).parent.parent==resolved_root
        assert digest(path)==sha and digest(final)==final_sha
        path.unlink()
        receipt['removed'].append(dict(path=str(path),sha256=sha,bytes=size,recoverablePayloadFrom=str(final)))
    receipt['freedBytes']=sum(r['bytes'] for r in receipt['removed'])
    with RECEIPT.open('x',encoding='utf-8') as stream:json.dump(receipt,stream,indent=2)
    print(json.dumps(receipt))


if __name__=='__main__':main()
