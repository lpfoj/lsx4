"""Attest the actual dirty checkout, including untracked files and nested submodules.

No checkout, index, timestamps or user files are changed. A release must compare
the same snapshot after packaging and again immediately before publication.
"""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import subprocess


def git(root, *args, check=True):
    result = subprocess.run(['git', '-C', str(root), *args], capture_output=True, check=check)
    return result.stdout


def inventory(root, prefix='', seen=None):
    seen = set() if seen is None else seen
    resolved = root.resolve(strict=True)
    if resolved in seen:
        raise RuntimeError('Cyclic submodule checkout')
    seen.add(resolved)
    head = git(root, 'rev-parse', 'HEAD').decode().strip()
    branch = git(root, 'branch', '--show-current').decode().strip()
    entries = {}
    repos = {prefix or '.': dict(head=head, branch=branch)}
    links = {}
    for entry in git(root, 'ls-files', '--stage', '-z').split(b'\0'):
        if not entry:
            continue
        meta, name = entry.split(b'\t', 1)
        mode, oid, stage = meta.decode().split()
        if stage != '0':
            raise RuntimeError('Unresolved Git conflict in ' + name.decode())
        if mode == '160000':
            links[name.decode()] = oid
    names = git(root, 'ls-files', '--cached', '--others', '--exclude-standard', '-z')
    for raw in sorted(set(names.split(b'\0')) - {b''}):
        name = raw.decode('utf-8')
        safe = PurePosixPath(name)
        if safe.is_absolute() or '..' in safe.parts:
            raise RuntimeError('Unsafe source path')
        path = root / name
        key = prefix + name
        if name in links:
            if path.is_dir() and (path / '.git').exists():
                child_entries, child_repos = inventory(path, key + '/', seen)
                entries.update(child_entries)
                repos.update(child_repos)
            else:
                entries[key] = dict(gitlink=links[name], checkoutAvailable=False)
            continue
        if path.is_symlink():
            entries[key] = dict(symlink=str(path.readlink()))
        elif path.is_file():
            with path.open('rb') as stream:
                entries[key] = dict(sha256=hashlib.file_digest(stream, 'sha256').hexdigest(),
                                    bytes=path.stat().st_size)
        elif not path.exists():

            entries[key] = dict(deleted=True)
        else:
            raise RuntimeError('Unexpected source entry: ' + key)
    return entries, repos


def snapshot(root):
    first = inventory(root)
    second = inventory(root)
    if first != second:
        raise RuntimeError('Workspace changed while hashing; retry after the writer finishes')
    files, repos = first
    encoded = json.dumps(dict(files=files, repositories=repos), sort_keys=True,
                         separators=(',', ':')).encode()
    return dict(schema='lsx4.release-workspace.v1', root=str(root.resolve()),
                digest=hashlib.sha256(encoded).hexdigest(), files=files,
                repositories=repos, includesUncommittedAndUntracked=True)


def differences(before, after):
    old, new = before['files'], after['files']
    return dict(added=sorted(new.keys() - old.keys()),
                removed=sorted(old.keys() - new.keys()),
                changed=sorted(name for name in old.keys() & new.keys() if old[name] != new[name]),
                repositoriesChanged=before['repositories'] != after['repositories'])


def artifact_identity(path):
    with path.open('rb') as stream:
        return dict(path=str(path.resolve()), bytes=path.stat().st_size,
                    sha256=hashlib.file_digest(stream, 'sha256').hexdigest())


def require_match(previous, current):
    if previous.get('schema') != current['schema'] or previous['root'] != current['root']:
        raise RuntimeError('Snapshot belongs to another workspace/schema')
    if previous['digest'] != current['digest']:
        raise RuntimeError('Refusing release: checkout changed after the build snapshot: '
                           + json.dumps(differences(previous, current)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('snapshot', 'verify', 'compare', 'attest', 'verify-artifact'))
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--artifact', type=Path)
    parser.add_argument('--receipt', type=Path)
    args = parser.parse_args()
    current = snapshot(args.root)
    if args.action == 'snapshot':
        args.manifest.parent.mkdir(parents=True, exist_ok=True)

        with args.manifest.open('x', encoding='utf-8') as stream:
            json.dump(current, stream, indent=2)
        print(json.dumps(dict(digest=current['digest'], files=len(current['files']),
                              repositories=len(current['repositories']), manifest=str(args.manifest))))
        return
    previous = json.loads(args.manifest.read_text(encoding='utf-8'))
    if args.action in ('attest', 'verify-artifact'):
        if args.artifact is None or args.receipt is None:
            parser.error('--artifact and --receipt are required for artifact verification')
        require_match(previous, current)
        identity = artifact_identity(args.artifact)
        if args.action == 'attest':


            if identity != artifact_identity(args.artifact):
                raise RuntimeError('Artifact changed while hashing')
            require_match(previous, snapshot(args.root))
            receipt = dict(schema='lsx4.release-artifact.v1', workspaceDigest=current['digest'],
                           manifest=str(args.manifest.resolve()), artifact=identity)
            args.receipt.parent.mkdir(parents=True, exist_ok=True)
            with args.receipt.open('x', encoding='utf-8') as stream:
                json.dump(receipt, stream, indent=2)
        else:
            receipt = json.loads(args.receipt.read_text(encoding='utf-8'))
            if (receipt.get('schema') != 'lsx4.release-artifact.v1'
                    or receipt['workspaceDigest'] != current['digest']
                    or receipt['manifest'] != str(args.manifest.resolve())
                    or receipt['artifact'] != identity):
                raise RuntimeError('Artifact or receipt does not match this build')
            require_match(previous, snapshot(args.root))
        print(json.dumps(dict(accepted=True, **identity, workspaceDigest=current['digest'])))
        return
    if previous.get('schema') != current['schema'] or previous['root'] != current['root']:
        raise RuntimeError('Snapshot belongs to another workspace/schema')
    delta = differences(previous, current)
    matches = previous['digest'] == current['digest']
    print(json.dumps(dict(matches=matches, **delta)))
    if args.action == 'verify' and not matches:
        raise SystemExit('Refusing release: checkout changed after the accepted build snapshot')


if __name__ == '__main__':
    main()
