#!/usr/bin/env python3
"""Restore the pinned Gold runtime into NEW directories, or verify it (default).

The Git HEAD remains the real upstream revision. No reset, clean, commit, source
seed mutation, timestamp adjustment, or build-object reuse occurs here.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / 'source-recipe/manifest.json'
GIT_OPTIONS = []


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fail(message):
    raise RuntimeError(message)


def relative_path(value):
    p = PurePosixPath(value)
    if not value or '\\' in value or ':' in value or p.is_absolute() or any(x in ('', '.', '..', '.git') for x in value.split('/')):
        fail(f'Unsafe recipe path: {value!r}')
    return p


def child(root, rel):
    p = root.joinpath(*relative_path(rel).parts)
    if not p.resolve().is_relative_to(root.resolve()):
        fail(f'Path escapes owned tree: {p}')
    return p


def run(root, *args, data=None):
    p = subprocess.run(['git', '-c', 'core.autocrlf=false', *GIT_OPTIONS, '-C', str(root), *args], input=data, capture_output=True)
    if p.returncode:
        fail(f'Git {args[0]} failed in {root}: {p.stderr.decode(errors="replace")}')
    return p.stdout


def normalized(data):
    return data.replace(b'\r\n', b'\n')


def restore_endings(data, row):
    if row['lineEndings'] == 'binary':
        if sha(data) != row['sha256']:
            fail(f'Binary source mismatch: {row["path"]}')
        return data
    data = normalized(data)
    if sha(data) != row['normalizedSha256']:
        fail(f'Normalized source mismatch: {row["path"]}')
    ending = row['lineEndings']
    if ending == 'CRLF':
        data = data.replace(b'\n', b'\r\n')
    elif ending == 'mixed':
        indices = row['crlfLineIndicesZeroBased']
        lines = data.splitlines(keepends=True)
        if len(indices) != len(set(indices)) or any(not isinstance(i, int) or i < 0 or i >= len(lines) or not lines[i].endswith(b'\n') for i in indices):
            fail(f'Invalid mixed ending map: {row["path"]}')
        crlf = set(indices)
        data = b''.join(line[:-1] + b'\r\n' if i in crlf else line for i, line in enumerate(lines))
    elif ending not in ('LF', 'binary'):
        fail(f'Unknown ending mode: {ending}')
    if sha(data) != row['sha256']:
        fail(f'Exact ending reconstruction mismatch: {row["path"]}')
    return data


def patch_bytes(step):
    p = child(HERE, step['path'])
    data = p.read_bytes()
    if sha(data) != step['sha256'] or sha(normalized(data)) != step['normalizedSha256']:
        fail(f'Patch identity mismatch: {p}')
    data = normalized(data)
    if prefix := step.get('stripTreePrefix'):
        relative_path(prefix.rstrip('/'))
        pieces = re.split(rb'(?=^--- a/)', data, flags=re.M)
        prefix = prefix.encode()
        data = b''.join(x for x in pieces if x.startswith(b'--- a/' + prefix))
        if not data:
            fail('Empty tree-specific patch')
        data = data.replace(b'--- a/' + prefix, b'--- a/').replace(b'+++ b/' + prefix, b'+++ b/')

    for path in re.findall(rb'^(?:---|\+\+\+) [ab]/([^\r\n]+)', data, re.M):
        relative_path(path.decode())
    return data


def load_recipe():
    recipe = json.loads(MANIFEST.read_text(encoding='utf8'))
    if recipe['schemaVersion'] != 1 or not re.fullmatch('[0-9a-f]{40}', recipe['upstream']['revision']):
        fail('Unsupported recipe schema/revision')
    for tree in recipe['trees'].values():
        seen = set()
        for row in tree['files']:
            relative_path(row['path'])
            key = row['path'].casefold()
            if key in seen or row['mode'] not in ('100644', '100755'):
                fail(f'Duplicate/unsupported file: {row["path"]}')
            seen.add(key)
        for step in tree['orderedPatches']:
            patch_bytes(step)
    return recipe


def checkout(root, source, revision):
    root.mkdir(parents=True, exist_ok=False)
    run(root, 'init', '--quiet')
    run(root, 'config', 'core.autocrlf', 'false')
    run(root, 'config', 'core.symlinks', 'false')


    run(root, 'fetch', '--quiet', '--depth=1', '--no-tags', str(source), revision)
    run(root, 'checkout', '--quiet', '--detach', 'FETCH_HEAD')
    if run(root, 'rev-parse', 'HEAD').decode().strip() != revision:
        fail(f'Checkout revision mismatch: {root}')


def require_local_git_metadata(target, allow_missing=False):
    """Reject redirected repository metadata before invoking Git in a checkout."""
    if target.is_symlink() or (hasattr(target, 'is_junction') and target.is_junction()):
        fail(f'Repository directory redirects: {target}')
    metadata = target / '.git'
    if metadata.is_symlink() or (hasattr(metadata, 'is_junction') and metadata.is_junction()):
        fail(f'Repository has external Git metadata: {target}')
    if not metadata.exists() and allow_missing:
        return
    if not metadata.is_dir() or not metadata.resolve().is_relative_to(target.resolve()):
        fail(f'Repository requires local Git metadata directory: {target}')


def verify_submodule(root, item):
    path = child(root, item['path'])
    require_local_git_metadata(path)
    if run(path, 'rev-parse', 'HEAD').decode().strip() != item['revision']:
        fail(f'Submodule revision mismatch: {path}')
    if run(path, 'status', '--porcelain', '--untracked-files=all'):
        fail(f'Submodule content changed: {path}')


    entries = []
    nested_gitlinks = []
    for entry in run(path, 'ls-tree', '-rz', 'HEAD').split(b'\0'):
        if not entry:
            continue
        meta, rel = entry.split(b'\t'); mode, kind, oid = meta.decode().split()
        if mode == '160000':


            p = child(path, rel.decode())
            if p.is_symlink() or (hasattr(p, 'is_junction') and p.is_junction()) or (p.exists() and (not p.is_dir() or any(p.iterdir()))):
                fail(f'Nested gitlink must remain uninitialized and empty: {p}')
            nested_gitlinks.append(dict(path=item['path']+'/'+rel.decode(), revision=oid, parentRevision=item['revision'], initialized=False))
            continue
        p = child(path, rel.decode())
        if p.is_symlink() or not p.is_file():
            fail(f'Unexpected submodule file type: {p}')
        entries.append((p, oid))
    batch = run(path, 'cat-file', '--batch', data=''.join(oid+'\n' for _, oid in entries).encode())
    cursor = 0
    for p, oid in entries:
        end = batch.index(b'\n', cursor)
        header = batch[cursor:end].decode().split()
        if header[:2] != [oid, 'blob']:
            fail(f'Unexpected submodule object: {p}')
        size = int(header[2]); cursor = end + 1
        blob = batch[cursor:cursor+size]; cursor += size+1
        if normalized(p.read_bytes()) != normalized(blob):
            fail(f'Submodule blob mismatch: {p}')
    return nested_gitlinks


def verify(root, recipe, check_dependencies=True):
    fex = root / 'fex-source'
    require_local_git_metadata(fex)
    if run(fex, 'rev-parse', 'HEAD').decode().strip() != recipe['upstream']['revision']:
        fail('Restored FEX HEAD is not the real upstream revision')
    summaries = {}
    for name, tree in recipe['trees'].items():
        tree_root = root / (name + '-source')
        expected = {r['path'] for r in tree['files']}
        for row in tree['files']:
            p = child(tree_root, row['path'])
            if p.is_symlink() or not p.is_file() or sha(p.read_bytes()) != row['sha256']:
                fail(f'Exact source mismatch: {p}')
        allowed_subtrees = set(tree['gitlinks'])
        actual = set()
        for current, dirs, files in os.walk(tree_root, followlinks=False):
            current = Path(current)
            dirs[:] = [d for d in dirs if d != '.git' and (current / d).relative_to(tree_root).as_posix() not in allowed_subtrees]
            if any((current / d).is_symlink() for d in dirs):
                fail('Unexpected directory symlink')
            for filename in files:
                actual.add((current / filename).relative_to(tree_root).as_posix())
        if actual != expected:
            fail(f'Source file set mismatch in {name}: extra={sorted(actual-expected)[:5]}, missing={sorted(expected-actual)[:5]}')
        summaries[name] = dict(files=len(expected), exactBytes=True)


    links = {}
    for entry in run(fex, 'ls-tree', '-rz', 'HEAD').split(b'\0'):
        if entry.startswith(b'160000 '):
            meta, rel = entry.split(b'\t'); links[rel.decode()] = meta.decode().split()[2]
    if links != recipe['trees']['fex']['gitlinks']:
        fail('Upstream gitlink set differs from the declared recipe')
    required = {item['path'] for item in recipe['requiredSubmodules']}
    for rel in links.keys() - required:
        p = child(fex, rel)
        if p.is_symlink() or (p.exists() and (not p.is_dir() or any(p.iterdir()))):
            fail(f'Nonrequired gitlink must remain uninitialized and empty: {p}')
    nested_gitlinks = []
    for item in recipe['requiredSubmodules']:
        if links.get(item['path']) != item['revision']:
            fail('Required submodule disagrees with upstream gitlink')
        if check_dependencies:
            nested_gitlinks.extend(verify_submodule(fex, item))
    return dict(recipeSha256=sha(MANIFEST.read_bytes()), fexHead=recipe['upstream']['revision'], trees=summaries, requiredSubmodules=recipe['requiredSubmodules'], nestedGitlinks=nested_gitlinks)


def prepare(root, recipe, seed, fetch):
    if root.exists() or root.is_symlink():
        fail(f'Preparation requires a nonexistent output directory: {root}')
    if not seed and not fetch:
        fail('Preparation requires --upstream-seed or explicit --fetch')
    root.parent.mkdir(parents=True, exist_ok=True)
    root.mkdir(exist_ok=False)
    checkout(root / 'fex-source', seed or recipe['upstream']['url'], recipe['upstream']['revision'])
    (root / 'adapter-source').mkdir()

    for name, tree in recipe['trees'].items():
        tree_root = root / (name + '-source')
        for step in tree['orderedPatches']:
            data = patch_bytes(step)
            run(tree_root, 'apply', '--check', '--whitespace=nowarn', '-', data=data)
            run(tree_root, 'apply', '--whitespace=nowarn', '-', data=data)
        for row in tree['files']:
            p = child(tree_root, row['path'])
            data = restore_endings(p.read_bytes(), row)
            if p.read_bytes() != data:
                p.write_bytes(data)
            if os.name != 'nt':
                p.chmod(0o755 if row['mode'] == '100755' else 0o644)
    return complete_dependencies(root, recipe, seed, fetch)


def incomplete_git_directory(target):
    """Only empty/unborn generated repositories may receive a first checkout."""
    require_local_git_metadata(target, allow_missing=True)
    if target.exists() and (not target.is_dir() or any(p.name != '.git' for p in target.iterdir())):
        fail(f'Incomplete dependency has unexpected worktree files: {target}')


def complete_dependencies(root, recipe, seed, fetch):
    if not seed and not fetch:
        fail('Dependency completion requires --upstream-seed or explicit --fetch')



    verify(root, recipe, check_dependencies=False)
    for item in recipe['requiredSubmodules']:
        target = child(root / 'fex-source', item['path'])
        require_local_git_metadata(target, allow_missing=True)
        if (target / '.git').exists():


            probe = subprocess.run(['git', '-C', str(target), 'rev-parse', '--verify', 'HEAD'], capture_output=True)
            if probe.returncode == 0:
                if probe.stdout.decode().strip() != item['revision']:
                    fail(f'Existing dependency has a different HEAD: {target}')
                verify_submodule(root / 'fex-source', item)
                continue
        incomplete_git_directory(target)
        source = child(seed, item['path']) if seed else item['url']
        target.mkdir(parents=True, exist_ok=True)
        run(target, 'init', '--quiet')
        run(target, 'config', 'core.autocrlf', 'false')
        run(target, 'config', 'core.symlinks', 'false')
        run(target, 'fetch', '--quiet', '--depth=1', '--no-tags', str(source), item['revision'])
        run(target, 'checkout', '--quiet', '--detach', 'FETCH_HEAD')
    return verify(root, recipe)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument('--prepare', action='store_true')
    operation.add_argument('--complete-dependencies', action='store_true', help='After exact source verification, finish only missing/unborn pinned submodules; never reset existing checkouts')
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--upstream-seed', type=Path)
    group.add_argument('--fetch', action='store_true')
    parser.add_argument('--receipt', type=Path)
    parser.add_argument('--disable-git-fsync', action='store_true', help='Explicit workaround for generated Git metadata on filesystems rejecting fsync; source SHA checks remain mandatory')
    args = parser.parse_args()
    if args.disable_git_fsync:


        GIT_OPTIONS.extend(['-c', 'core.fsync=-all', '-c', 'fetch.unpackLimit=1'])
    root = args.output.resolve()
    recipe = load_recipe()
    seed = args.upstream_seed.resolve() if args.upstream_seed else None
    if args.prepare:
        result = prepare(root, recipe, seed, args.fetch)
    elif args.complete_dependencies:
        result = complete_dependencies(root, recipe, seed, args.fetch)
    else:
        result = verify(root, recipe)
    result['sourceRoot'] = str(root)
    result['gitMetadataFsync'] = 'disabled-explicitly' if args.disable_git_fsync else 'default'
    if args.receipt:
        if args.receipt.resolve().is_relative_to(root):
            fail('Keep receipts outside the immutable source tree')
        args.receipt.parent.mkdir(parents=True, exist_ok=True)
        args.receipt.write_text(json.dumps(result, indent=2)+'\n', encoding='utf8')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, OSError, ValueError, KeyError) as exc:
        print(f'Source recipe failed: {exc}', file=sys.stderr)
        sys.exit(1)
