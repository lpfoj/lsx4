#!/usr/bin/env python3
"""Find the originals of released link inputs whose /private/tmp copies are gone.

Release links reference copies named link-inputs/<sha256(original path)[:16]>/<name>.
For every missing input this walks the given roots (Spotlight skips hidden .build
directories), keeps the file whose path hash matches, and accepts it only if its content
hash equals the one recorded in the release's frozen-link-inputs.json; inputs without a
path hash are matched by name and content. Writes {missing: original} JSON.
"""
import argparse
import hashlib
import json
import os
import re
from pathlib import Path

COPY = re.compile(r"/link-inputs/([0-9a-f]{16})/[^/]+$")


def content_sha(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--link", type=Path, required=True, help="release-link-command.json")
    ap.add_argument("--frozen", type=Path, nargs="+", required=True, help="frozen-link-inputs.json files")
    ap.add_argument("--roots", type=Path, nargs="+", required=True, help="directories to search")
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    expected = {}
    for path in args.frozen:
        expected.update(json.loads(path.read_text()))
    link = json.loads(args.link.read_text())
    missing = [a for a in link if a.startswith("/") and a.endswith((".a", ".o")) and not os.path.exists(a)]
    names = {Path(t).name for t in missing}
    by_path_hash, by_name = {}, {}
    for root in args.roots:
        for current, _, files in os.walk(root):
            for name in files:
                if name in names:
                    candidate = os.path.join(current, name)
                    by_path_hash[hashlib.sha256(candidate.encode()).hexdigest()[:16]] = candidate
                    by_name.setdefault(name, []).append(candidate)
    found, unresolved = {}, []
    for target in missing:
        match = COPY.search(target)
        want = expected.get(target)
        hit = None
        candidate = by_path_hash.get(match.group(1)) if match else None
        if candidate and Path(candidate).name == Path(target).name and (want is None or content_sha(candidate) == want):
            hit = candidate
        if hit is None and want is not None:
            hit = next((c for c in by_name.get(Path(target).name, []) if content_sha(c) == want), None)
        if hit:
            found[target] = hit
        else:
            unresolved.append(target)
    args.output.write_text(json.dumps({"found": found, "unresolved": unresolved}, indent=1) + "\n")
    print(f"missing {len(missing)}, recovered {len(found)}, unresolved {len(unresolved)}")
    for target in unresolved:
        print("UNRESOLVED", target, "(no recorded hash)" if target not in expected else "")


if __name__ == "__main__":
    main()
