"""Roundtrip-verified compression of superseded verbose diagnostics, not sources."""
from pathlib import Path
import hashlib,json,zipfile
ROOT=Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030')
def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def main(labels=('own-R93SchedulerOS','own-R95First')):
    assert labels and set(labels)<={'own-R93SchedulerOS','own-R95First','own-R96Groups'}
    for label in labels:
        folder=ROOT/label;assert folder.resolve(strict=True).parent==ROOT and not folder.is_symlink()
        assert json.loads((folder/'receipt.json').read_text())['tracePullExit']==0
        archive=folder/'retained-text-lossless.zip';receipt=folder/'retained-text-lossless.json'
        assert not archive.exists() and not receipt.exists()
        entries=[]
        for name in ('samples.txt','report.txt','native-logcat.txt'):
            path=folder/name;assert path.resolve(strict=True).parent==folder and not path.is_symlink()
            entries.append(dict(name=name,bytes=path.stat().st_size,sha256=sha(path)))
        with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for e in entries:z.write(folder/e['name'],e['name'])
            z.writestr('digests.json',json.dumps(entries,indent=2))
        with zipfile.ZipFile(archive) as z:
            assert z.testzip() is None
            for e in entries:
                with z.open(e['name']) as stream:assert hashlib.file_digest(stream,'sha256').hexdigest()==e['sha256']
        result=dict(archive=str(archive),archiveSha256=sha(archive),entries=entries,
            roundtripVerified=True,restoreTo=str(folder),removed=[])
        with receipt.open('x') as stream:json.dump(result,stream,indent=2)
        for e in entries:
            path=folder/e['name'];assert sha(path)==e['sha256'];path.unlink();result['removed'].append(e['name'])
        receipt.write_text(json.dumps(result,indent=2))
        print(json.dumps(dict(folder=label,allBytesRecoverable=True,freedBytes=sum(e['bytes'] for e in entries)-archive.stat().st_size)),flush=True)
if __name__=='__main__':main()
