"""Remove only superseded derived .o files after retained ELF archive proof."""
from pathlib import Path
import hashlib,json,zipfile
ROOT=Path(r'C:/Users/Litesav/AppData/Local/Temp')
def sha(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
def main(versions=(93,94,95)):
    assert versions in ((93,94,95),(96,97))
    output=(ROOT/'lsx4-deep-parity-20261030/cleanup-r93-r95-objects.json' if versions==(93,94,95) else
        Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b/cleanup-r96-r97-objects.json'))
    assert not output.exists();entries=[]
    for version in versions:
        folder=ROOT/('lsx4-sons-r'+str(version)+'-20261028')
        assert folder.resolve(strict=True).parent==ROOT and not folder.is_symlink()
        current=json.loads((ROOT/'lsx4-primary-parity-20261029/state.json').read_text())
        assert Path(current['nativeUpdate']['source']).resolve()!=folder
        proof=json.loads((folder/'verification.json').read_text())
        assert proof['sourceFreeze'] and not proof['apkBuilt'] and not proof['ps4BuiltOrReplaced']
        archive=folder/'retained-cores-lossless.zip'
        archived=json.loads((folder/'retained-cores-lossless.json').read_text())
        assert archived['losslessRoundtripVerified'] and sha(archive)==archived['archiveSha256']
        with zipfile.ZipFile(archive) as z:
            for e in archived['files']:
                with z.open(e['name']) as stream:assert hashlib.file_digest(stream,'sha256').hexdigest()==e['sha256']
        assert json.loads((folder/'source-inputs-before.json').read_text())==json.loads((folder/'source-inputs-after.json').read_text())
        for name in ('runtime_api.ps5.o','vulkan_presenter.ps5.o','gen5_compute_recompiler.ps5.o'):
            path=folder/name
            assert path.resolve(strict=True).parent==folder and not path.is_symlink()
            with path.open('rb') as stream:head=stream.read(20)
            assert head[:6]==b'\x7fELF\x02\x01' and int.from_bytes(head[16:18],'little')==1 and int.from_bytes(head[18:20],'little')==183
            entries.append(dict(path=str(path),sha256=sha(path),bytes=path.stat().st_size,removed=False))
    with output.open('x') as stream:json.dump(dict(derivedObjectsOnly=True,entries=entries),stream,indent=2)
    for e in entries:
        path=Path(e['path']);assert sha(path)==e['sha256'];path.unlink();e['removed']=True
    output.write_text(json.dumps(dict(derivedObjectsOnly=True,entries=entries),indent=2))
    print(json.dumps(dict(objects=len(entries),freedBytes=sum(e['bytes'] for e in entries),sourcesAndRetainedCoresUntouched=True)))
if __name__=='__main__':main()
