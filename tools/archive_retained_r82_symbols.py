"""Losslessly archive exact superseded R82 debug ELF/objects, retain all bytes."""
from pathlib import Path
import hashlib,json,zipfile
ROOT=Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030/R82-line-symbolsv2')
OUT=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b/R82-symbols-lossless.zip')
def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def main():
    root=ROOT.resolve(strict=True);assert not ROOT.is_symlink() and root==ROOT
    assert not OUT.exists() and OUT.parent.resolve(strict=True)==OUT.parent
    proof=json.loads(globals().get('PROOF_PATH',ROOT/'verification.json').read_text())
    assert proof['attributionAllowed'] and not proof['deployed']
    names=globals().get('FILES',('liblsx4_executor_ps5_android.so.linked','runtime_api.ps5.o',
           'vulkan_presenter.ps5.o','gen5_compute_recompiler.ps5.o'))
    assert names in (('liblsx4_executor_ps5_android.so.linked','runtime_api.ps5.o',
           'vulkan_presenter.ps5.o','gen5_compute_recompiler.ps5.o'),('liblsx4_executor_ps5_android.so.linked',))
    rows=[]
    for name in names:
        path=ROOT/name;assert not path.is_symlink() and path.resolve(strict=True).parent==root
        rows.append(dict(name=name,sha256=sha(path),bytes=path.stat().st_size))
    assert rows[0]['sha256']==proof['symbolsSha256']
    with zipfile.ZipFile(OUT,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        for row in rows:archive.write(ROOT/row['name'],row['name'])
        archive.writestr('retained-digests.json',json.dumps(rows,indent=2))
    with zipfile.ZipFile(OUT) as archive:
        assert archive.testzip() is None
        for row in rows:
            with archive.open(row['name']) as stream:
                assert hashlib.file_digest(stream,'sha256').hexdigest()==row['sha256']
    receipt=dict(archive=str(OUT),archiveSha256=sha(OUT),restoreByExtractingExactEntriesTo=str(ROOT),
                 files=rows,losslessRoundtripVerified=True,removedUncompressed=[])

    for row in rows:
        path=ROOT/row['name'];assert path.resolve(strict=True).parent==root and sha(path)==row['sha256']
        path.unlink();receipt['removedUncompressed'].append(str(path))
    with OUT.with_suffix('.json').open('x') as stream:json.dump(receipt,stream,indent=2)
    print(json.dumps(dict(archiveBytes=OUT.stat().st_size,freedOnC=sum(r['bytes'] for r in rows),
                         recoverable=True,archive=str(OUT))))
if __name__=='__main__':main()
