"""Restore one checksum-proven debug artifact, never a deployed native core."""
from pathlib import Path
import hashlib,json,zipfile,sys
ROOT=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b')
def main(park=False):
    archive=ROOT/'R92-symbols-lossless.zip'
    receipt=json.loads(archive.with_suffix('.json').read_text())
    with archive.open('rb') as stream:assert hashlib.file_digest(stream,'sha256').hexdigest()==receipt['archiveSha256']
    assert receipt['losslessRoundtripVerified'] and len(receipt['files'])==1
    root=Path(receipt['restoreByExtractingExactEntriesTo']).resolve(strict=True)
    assert root==Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-R92-exact-symbols')
    row=receipt['files'][0];assert row['name']=='liblsx4_executor_ps5_android.so.linked'
    target=root/row['name'];assert target.parent.resolve(strict=True)==root and not target.is_symlink()
    if park:
        assert target.is_file()
        with target.open('rb') as stream:assert hashlib.file_digest(stream,'sha256').hexdigest()==row['sha256']
        with zipfile.ZipFile(archive) as z:
            with z.open(row['name']) as stream:assert hashlib.file_digest(stream,'sha256').hexdigest()==row['sha256']
        target.unlink()
        print('Re-parked exact R92 debug bytes in verified lossless archive; device unchanged')
        return
    assert not target.exists()
    with zipfile.ZipFile(archive) as z:
        with z.open(row['name']) as source,target.open('xb') as output:
            while block:=source.read(1024*1024):output.write(block)
    with target.open('rb') as stream:assert hashlib.file_digest(stream,'sha256').hexdigest()==row['sha256']
    print('Restored exact R92 debug bytes; device unchanged')
if __name__=='__main__':
    assert sys.argv[1:] in ([],['--park'])
    main(bool(sys.argv[1:]))
