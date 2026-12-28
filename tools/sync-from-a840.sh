#!/usr/bin/env bash
                                                                                                           
                                                                                                            
set -euo pipefail

SRC_ROOT=${SRC_ROOT:-/d/LProj/PetProj/lsx4-a840-hud-wt}
DST_ROOT=${DST_ROOT:-/d/LProj/PetProj/lsx4-opt-wt}
export GIT_OPTIONAL_LOCKS=0

FILTER_PY=$(cat <<'PYEOF'
import sys, re
keep = re.compile(r'^(src/|tests/|docs/|scripts/|tools/|cmake/|checkpoints/|android-app/(app/src/|pkg-extractor-rs/(src|Cargo)|[^/]+[.](gradle|kts|properties|pro)$)|[A-Za-z0-9_.-]+[.](md|toml|txt|json)$|CMakeLists[.]txt$|CMakePresets[.]json$|AGENTS[.]md$)')
drop = re.compile(r'(^|/)(__pycache__|[.]cxx|build|target)/|(^|/)[.]codex-|-process[.]json$|[.](png|log|xml|obj|apk|so|bin)$|^[$]null$')
data = sys.stdin.buffer.read()
for p in data.split(b'\0'):
    if not p:
        continue
    s = p.decode('utf-8', 'surrogateescape')
    if keep.search(s) and not drop.search(s):
        sys.stdout.buffer.write(p + b'\0')
PYEOF
)

filter_untracked() {
    python3 -c "$FILTER_PY"
}

snapshot() {
    local src=$1 dst=$2 ref=$3 label=$4 patch_excl=$5
    local head_sha tmpidx patch tree prev parents commit
    head_sha=$(git -C "$src" rev-parse HEAD)
    if ! git -C "$dst" cat-file -e "$head_sha^{commit}" 2>/dev/null; then
        echo "[$label] source HEAD $head_sha missing in destination object db" >&2
        return 2
    fi
    tmpidx=$(mktemp); patch=$(mktemp)
    (
        export GIT_INDEX_FILE=$tmpidx
        git -C "$dst" read-tree "$head_sha"
        git -C "$src" diff HEAD --binary --no-color --ignore-submodules=all -- . $patch_excl > "$patch"
        if [ -s "$patch" ]; then
            git -C "$dst" apply --cached --whitespace=nowarn "$patch"
        fi
        added=0
        while IFS= read -r -d '' f; do
            sha=$(git -C "$dst" hash-object -w -- "$src/$f")
            mode=100644; [ -x "$src/$f" ] && mode=100755
            git -C "$dst" update-index --add --cacheinfo "$mode,$sha,$f"
            added=$((added+1))
        done < <(git -C "$src" ls-files --others --exclude-standard -z | filter_untracked)
        echo "[$label] untracked files mirrored: $added"
        git -C "$dst" write-tree > "$tmpidx.tree"
    )
    tree=$(cat "$tmpidx.tree")
    rm -f "$tmpidx" "$tmpidx.tree" "$patch"
    prev=$(git -C "$dst" rev-parse -q --verify "refs/heads/$ref" 2>/dev/null || true)
    if [ -n "$prev" ] && [ "$(git -C "$dst" rev-parse "$prev^{tree}")" = "$tree" ]; then
        echo "[$label] mirror unchanged ($prev)"
        return 0
    fi
    parents="-p $head_sha"
    if [ -n "$prev" ]; then
        if git -C "$dst" merge-base --is-ancestor "$head_sha" "$prev"; then
            parents="-p $prev"
        else
            parents="-p $prev -p $head_sha"
        fi
    fi
    commit=$(git -C "$dst" commit-tree "$tree" $parents -m "mirror: $label dirty snapshot $(date -u +%Y-%m-%dT%H:%M:%SZ) (base $head_sha)")
    git -C "$dst" update-ref "refs/heads/$ref" "$commit"
    echo "[$label] mirror -> $commit"
}

merge_mirror() {
    local dst=$1 ref=$2 label=$3
    if [ -n "$(git -C "$dst" status --porcelain --untracked-files=no --ignore-submodules=all)" ]; then
        echo "[$label] destination has uncommitted tracked changes; commit them before merging" >&2
        return 3
    fi
    if git -C "$dst" merge-base --is-ancestor "refs/heads/$ref" HEAD; then
        echo "[$label] already contains mirror"
        return 0
    fi
    if git -C "$dst" merge --no-edit "refs/heads/$ref"; then
        echo "[$label] merged $(git -C "$dst" rev-parse --short HEAD)"
    else
        echo "[$label] MERGE CONFLICT - resolve in $dst, then commit" >&2
        return 4
    fi
}

echo "== superproject =="
snapshot "$SRC_ROOT" "$DST_ROOT" mirror/a840 superproject ":(exclude)externals :(exclude)artifacts :(exclude)funnel-arm"
echo "== funnel-arm =="
snapshot "$SRC_ROOT/funnel-arm" "$DST_ROOT/funnel-arm" mirror/a840-funnel funnel-arm ""
if [ "${1:-}" != "--no-merge" ]; then
    merge_mirror "$DST_ROOT/funnel-arm" mirror/a840-funnel funnel-arm
    merge_mirror "$DST_ROOT" mirror/a840 superproject
fi
