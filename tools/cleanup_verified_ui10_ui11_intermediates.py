"""Authorized cleanup of exactly four duplicate APK intermediates, keep signed finals."""
import json
from cleanup_verified_ui8_ui9_intermediates import ROOT, digest, payload

RECEIPT=ROOT.parent/'lsx4-deep-parity-20261030/cleanup-ui10-ui11.json'


def main(groups=None,receipt=RECEIPT):
    assert not receipt.exists() and receipt.resolve().parent==RECEIPT.parent.resolve()
    root=ROOT.resolve(strict=True)
    rows=[];retained=[]
    if groups is None:
        groups=[('APK-ui-alignment'+str(v),'LSX4-0.1.9-ui-alignment'+str(v)+'-private.apk') for v in (10,11)]
    for folder,filename in groups:
        assert '/' not in folder and '\\' not in folder and '/' not in filename and '\\' not in filename
        assert folder.startswith('APK-') and filename.startswith('LSX4-') and filename.endswith('-private.apk')
        directory=ROOT/folder
        assert not directory.is_symlink() and directory.resolve(strict=True).parent==root
        final=directory/filename
        assert not final.is_symlink() and final.resolve(strict=True).parent==directory.resolve()
        expected=payload(final);final_sha=digest(final)
        retained.append(dict(path=str(final),sha256=final_sha,payloadEntries=len(expected)))
        for name in ('aligned.apk','unsigned.apk'):
            path=directory/name
            assert not path.is_symlink() and path.resolve(strict=True).parent==directory.resolve()
            assert payload(path)==expected,'Not a duplicate: preserve all candidates'
            rows.append(dict(path=str(path),sha256=digest(path),bytes=path.stat().st_size,
                             recoverablePayloadFrom=str(final),finalSha256=final_sha))
    for row in rows:
        from pathlib import Path
        path=Path(row['path']);final=Path(row['recoverablePayloadFrom'])
        assert path.name in ('aligned.apk','unsigned.apk') and path.resolve(strict=True).parent.parent==root
        assert digest(path)==row['sha256'] and digest(final)==row['finalSha256']

    result=dict(authorized='Human: remove intermediate files yourself',retained=retained,removed=[],freedBytes=0)
    for row in rows:
        path=Path(row['path']);assert digest(path)==row['sha256']
        path.unlink();result['removed'].append(row);result['freedBytes']+=row['bytes']
    with receipt.open('x',encoding='utf-8') as stream:json.dump(result,stream,indent=2)
    print(json.dumps(dict(freedBytes=result['freedBytes'],receipt=str(receipt),removed=len(rows))))


if __name__=='__main__':
    import sys
    assert sys.argv[1:] in (['--delete-verified'],['--delete-driver5-ui12'],['--delete-ui6-ui7'])
    if sys.argv[1:] == ['--delete-ui6-ui7']:
        main([('APK-ui-directory6','LSX4-0.1.9-ui-directory6-private.apk'),
              ('APK-ui-directory7','LSX4-0.1.9-ui-directory7-private.apk')],
             RECEIPT.with_name('cleanup-ui6-ui7.json'))
    elif sys.argv[1:] == ['--delete-driver5-ui12']:
        main([('APK-drivers5','LSX4-0.1.9-drivers5-private.apk'),
              ('APK-ui-alignment12','LSX4-0.1.9-ui-alignment12-private.apk')],
             RECEIPT.with_name('cleanup-driver5-ui12.json'))
    else:main()
