"""Record a git worktree's uncommitted state as a commit without touching it.

The working tree, the real index and HEAD stay unchanged: the snapshot is built in a
temporary index from HEAD plus every path `git status` reports (modified, added,
deleted, untracked-but-not-ignored). Gitlinks are never re-read from disk; pass
--gitlink path=sha to point one at a snapshot of the nested repository.
"""
import argparse
import os
import subprocess
import sys
import tempfile


def git(repo, *args, env=None, data=None):
    return subprocess.run(['git', '-C', repo, *args], input=data, env=env,
                          capture_output=True, check=True).stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('repo')
    ap.add_argument('ref')
    ap.add_argument('message')
    ap.add_argument('--gitlink', action='append', default=[])
    a = ap.parse_args()

    gitlinks = {line.split('\t', 1)[1] for line in git(a.repo, 'ls-files', '-s').decode().splitlines()
                if line.startswith('160000 ')}
    entries = git(a.repo, 'status', '--porcelain=v1', '-z', '--untracked-files=all',
                  '--ignore-submodules=all').split(b'\0')
    add, remove = [], []
    i = 0
    while i < len(entries):
        e = entries[i]
        i += 1
        if not e:
            continue
        xy, path = e[:2], e[3:]
        if xy[:1] in (b'R', b'C'):
            if xy[:1] == b'R':
                remove.append(entries[i])
            i += 1
        if path.decode('utf-8', 'surrogateescape') in gitlinks:
            continue
        (remove if b'D' in xy else add).append(path)

    fd, idx = tempfile.mkstemp(prefix='snapidx-', dir=git(a.repo, 'rev-parse', '--absolute-git-dir').decode().strip())
    os.close(fd)
    os.remove(idx)
    env = dict(os.environ, GIT_INDEX_FILE=idx)
    try:
        git(a.repo, 'read-tree', 'HEAD', env=env)
        for paths, flag in ((add, '--add'), (remove, '--remove')):
            if paths:
                git(a.repo, 'update-index', flag, '-z', '--stdin', env=env, data=b'\0'.join(paths) + b'\0')
        for link in a.gitlink:
            path, sha = link.split('=', 1)
            git(a.repo, 'update-index', '--cacheinfo', f'160000,{sha},{path}', env=env)
        tree = git(a.repo, 'write-tree', env=env).decode().strip()
    finally:
        if os.path.exists(idx):
            os.remove(idx)
    commit = git(a.repo, 'commit-tree', tree, '-p', 'HEAD', '-m', a.message).decode().strip()
    git(a.repo, 'update-ref', a.ref, commit)
    print(f'{a.ref} {commit} (+{len(add)} files, -{len(remove)} files)')


if __name__ == '__main__':
    sys.exit(main())
