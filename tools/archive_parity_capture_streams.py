"""Lossless archival of explicit completed old traces, never active captures."""
from pathlib import Path
import hashlib,json,os,zipfile

ROOT=Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030')
DEST=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b')
FOLDERS=('own-R84SmallPool','own-R84OffWaterfall','own-R86Collision','own-R88Buffer')
NAMES=('schedule.perfetto-trace','cpu.data','samples.txt','report.txt',
       'hardware-stat.txt','maps-before.txt','native-logcat.txt')
LABEL='completed-old-capture-streams-20261030'

def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

def main():
    assert ROOT.resolve(strict=True)==ROOT and not ROOT.is_symlink()
    assert DEST.resolve(strict=True)==DEST and not DEST.is_symlink()
    assert LABEL and all(c.isalnum() or c=='-' for c in LABEL)
    archive=DEST/(LABEL+'.zip')
    receipt=DEST/(LABEL+'.json')
    assert not receipt.exists()
    entries=[]
    for name in FOLDERS:
        folder=ROOT/name
        assert folder.resolve(strict=True).parent==ROOT and not folder.is_symlink()
        proof=json.loads((folder/'receipt.json').read_text())
        assert proof['mode']=='own' and proof['traceExit']==0 and proof['recordExit']==0
        for leaf in NAMES:
            path=folder/leaf
            assert path.is_file() and not path.is_symlink() and path.resolve(strict=True).parent==folder,path
            entries.append(dict(relative=path.relative_to(ROOT).as_posix(),bytes=path.stat().st_size,sha256=sha(path)))
    if not archive.exists():
        with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=4) as z:
            for e in entries:z.write(ROOT/e['relative'],e['relative'])
            z.writestr('original-stream-digests.json',json.dumps(entries,indent=2))
    with zipfile.ZipFile(archive) as z:
        manifest=json.loads(z.read('original-stream-digests.json'))
        for e in manifest:e['relative']=e['relative'].replace('\\','/')
        assert manifest==entries
        assert sorted(z.namelist())==sorted([e['relative'] for e in entries]+['original-stream-digests.json'])
        assert z.testzip() is None
        for e in entries:
            with z.open(e['relative']) as stream:
                assert hashlib.file_digest(stream,'sha256').hexdigest()==e['sha256']
    result=dict(archive=str(archive),archiveSha256=sha(archive),restoreRoot=str(ROOT),
        entries=entries,roundtripVerified=True,removedUncompressed=[])
    with receipt.open('x') as stream:
        json.dump(result,stream,indent=2);stream.flush();os.fsync(stream.fileno())
    for e in entries:
        path=ROOT/e['relative']
        assert path.resolve(strict=True).parent==ROOT/Path(e['relative']).parent
        assert not path.is_symlink() and sha(path)==e['sha256']
        path.unlink();result['removedUncompressed'].append(str(path))
    receipt.write_text(json.dumps(result,indent=2))
    print(json.dumps(dict(archive=str(archive),files=len(entries),
        freedOnC=sum(e['bytes'] for e in entries),storedOnD=archive.stat().st_size,allBytesRecoverable=True)))

if __name__=='__main__':main()
