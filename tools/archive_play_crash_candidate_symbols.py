"""Lossless, checksum-verified compression of superseded crash-candidate symbols."""
from pathlib import Path
import argparse
import hashlib
import json
import subprocess

ROOTS = {
    'v6': Path('D:/LProj/PetProj/artifacts/play-crash-cores-20261031-v6'),
    'v7': Path('C:/Users/Litesav/AppData/Local/Temp/lsx4-play-crash-fixes-20261031/cores-v7'),
    'v9': Path('C:/Users/Litesav/AppData/Local/Temp/lsx4-play-crash-fixes-20261031/cores-v9'),
}
DEST = Path('D:/LProj/PetProj/artifacts')
SEVEN = Path('C:/Program Files/7-Zip/7z.exe')
NAMES = ('liblsx4_executor_android.so.symbols', 'liblsx4_executor_ps5_android.so.symbols')


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version', choices=ROOTS)
    args = parser.parse_args()
    root = ROOTS[args.version].resolve(strict=True)
    assert root == ROOTS[args.version] and not root.is_symlink()
    archive = DEST / ('play-crash-' + args.version + '-symbols-recoverable.7z')
    receipt = archive.with_suffix('.json')
    assert not archive.exists() and not receipt.exists()
    rows = []
    for name in NAMES:
        path = root / name
        assert not path.is_symlink() and path.resolve(strict=True).parent == root
        rows.append(dict(name=name, bytes=path.stat().st_size, sha256=sha(path)))
    subprocess.run([str(SEVEN), 'a', '-t7z', '-mx=5', '-mmt=2', '-md=16m',
                    str(archive), *NAMES], cwd=root, check=True)
    subprocess.run([str(SEVEN), 't', str(archive)], check=True)
    for row in rows:
        process = subprocess.Popen([str(SEVEN), 'x', '-so', str(archive), row['name']],
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        assert hashlib.file_digest(process.stdout, 'sha256').hexdigest() == row['sha256']
        assert process.wait(timeout=30) == 0
    proof = dict(archive=str(archive), archiveSha256=sha(archive), files=rows,
                 restoreByExtractingExactEntriesTo=str(root), losslessRoundtripVerified=True,
                 removedUncompressed=[])


    for row in rows:
        path = root / row['name']
        assert path.resolve(strict=True).parent == root and sha(path) == row['sha256']
        path.unlink()
        proof['removedUncompressed'].append(str(path))
    with receipt.open('x', encoding='utf-8') as output:
        json.dump(proof, output, indent=2)
    print(json.dumps(dict(archive=str(archive), archiveBytes=archive.stat().st_size,
                          recoveredBytes=sum(row['bytes'] for row in rows), recoverable=True)))


if __name__ == '__main__':
    main()
