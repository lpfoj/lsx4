"""Remove only four byte-verified duplicate APK intermediates, keep signed finals."""
import json
from pathlib import Path
import sys
from cleanup_verified_ui8_ui9_intermediates import digest, payload

ROOT=Path(r'D:/LProj/PetProj/artifacts/firebase-android-20261027')
RECEIPT=Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030/cleanup-firebase3-4.json')

def main(versions=(3,4)):
    assert versions in ((1,2),(3,4))
    assert sys.argv[1:]==['--delete-verified'] and not RECEIPT.exists()
    root=ROOT.resolve(strict=True);rows=[];retained=[]
    assert not ROOT.is_symlink() and root==ROOT
    for version in versions:
        directory=ROOT/('APK-firebase'+str(version))
        assert not directory.is_symlink() and directory.resolve(strict=True).parent==root
        final=directory/('LSX4-0.1.9-firebase'+str(version)+'-private.apk')
        assert not final.is_symlink() and final.resolve(strict=True).parent==directory
        expected=payload(final);final_sha=digest(final)
        retained.append(dict(path=str(final),sha256=final_sha,payloadEntries=len(expected)))
        for filename in ('aligned.apk','unsigned.apk'):
            path=directory/filename
            assert not path.is_symlink() and path.resolve(strict=True).parent==directory
            assert payload(path)==expected,'Different payload, no deletion permitted'
            rows.append(dict(path=str(path),sha256=digest(path),bytes=path.stat().st_size,
                             recoverablePayloadFrom=str(final),finalSha256=final_sha))

    for row in rows:
        path=Path(row['path']);final=Path(row['recoverablePayloadFrom'])
        assert path.name in ('aligned.apk','unsigned.apk') and path.resolve(strict=True).parent.parent==root
        assert digest(path)==row['sha256'] and digest(final)==row['finalSha256']
    result=dict(authorized='Human: remove intermediate files yourself',retained=retained,removed=[],freedBytes=0)
    for row in rows:
        path=Path(row['path']);assert digest(path)==row['sha256'];path.unlink()
        result['removed'].append(row);result['freedBytes']+=row['bytes']
    with RECEIPT.open('x',encoding='utf-8') as stream:json.dump(result,stream,indent=2)
    print(json.dumps(dict(freedBytes=result['freedBytes'],receipt=str(RECEIPT),removed=len(rows))))

if __name__=='__main__':main()
