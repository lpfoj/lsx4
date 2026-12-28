"""Lossless bounded archival of exact superseded parity ELFs, never current."""
from pathlib import Path
import hashlib,json,zipfile
ROOT=Path(r'C:/Users/Litesav/AppData/Local/Temp')
STATE=ROOT/'lsx4-primary-parity-20261029/state.json'
VERSIONS=(65,66,67,68,69,70,71,72,73,75,76,78,79,80,81,83,84,85,86,87,88,89,90,91)
def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def main():
    root=ROOT.resolve(strict=True);assert not ROOT.is_symlink() and root==ROOT
    total=0
    for version in VERSIONS:
        folder=ROOT/('lsx4-sons-r'+str(version)+'-20261028')
        assert not folder.is_symlink() and folder.resolve(strict=True).parent==root
        proof=json.loads((folder/'verification.json').read_text())
        assert proof['sourceFreeze'] and not proof['apkBuilt'] and not proof['ps4BuiltOrReplaced']
        current=json.loads(STATE.read_text())
        assert Path(current['nativeUpdate']['source']).resolve()!=folder
        assert current['primaryCore']!=proof['ps5']
        if version in (98,101,102,104):


            destination=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b')
            assert destination.resolve(strict=True)==destination and not destination.is_symlink()
            archive=destination/('r'+str(version)+'-retained-cores-lossless.zip')
            receipt=destination/('r'+str(version)+'-retained-cores-lossless.json')
        else:
            archive=folder/'retained-cores-lossless.zip';receipt=folder/'retained-cores-lossless.json'
        assert not archive.exists() and not receipt.exists()
        entries=[]
        for name,key in (('liblsx4_executor_ps5_android.so','ps5'),('liblsx4_executor_ps5_android.so.linked','linkedSha256')):
            path=folder/name;assert not path.is_symlink() and path.resolve(strict=True).parent==folder
            assert sha(path)==proof[key]
            with path.open('rb') as stream:header=stream.read(20)
            assert header[:6]==b'\x7fELF\x02\x01' and int.from_bytes(header[16:18],'little')==3
            assert int.from_bytes(header[18:20],'little')==183
            entries.append(dict(name=name,sha256=proof[key],bytes=path.stat().st_size))
        with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for e in entries:z.write(folder/e['name'],e['name'])
            z.writestr('retained-digests.json',json.dumps(entries,indent=2))
        with zipfile.ZipFile(archive) as z:
            assert z.testzip() is None
            for e in entries:
                with z.open(e['name']) as stream:assert hashlib.file_digest(stream,'sha256').hexdigest()==e['sha256']
        result=dict(archive=str(archive),archiveSha256=sha(archive),files=entries,
                    losslessRoundtripVerified=True,restoreTo=str(folder),removedUncompressed=[])
        with receipt.open('x') as stream:json.dump(result,stream,indent=2)
        current=json.loads(STATE.read_text())
        assert Path(current['nativeUpdate']['source']).resolve()!=folder and current['primaryCore']!=proof['ps5']
        for e in entries:
            path=folder/e['name'];assert path.resolve(strict=True).parent==folder and sha(path)==e['sha256']
            path.unlink();result['removedUncompressed'].append(str(path))
        receipt.write_text(json.dumps(result,indent=2))
        saved=sum(e['bytes'] for e in entries)-archive.stat().st_size;total+=saved
        print(json.dumps(dict(version=version,netFreedBytes=saved,allBytesRecoverable=True)),flush=True)
    print(json.dumps(dict(netFreedBytes=total,archives=len(VERSIONS))))
if __name__=='__main__':main()
