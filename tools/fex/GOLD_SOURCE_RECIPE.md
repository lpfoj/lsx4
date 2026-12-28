# Gold private FEX source recipe

The manifest in `source-recipe/manifest.json` restores the S17 private runtime
plus the separately marked 2026-10-31 crash-fix candidate, including L65/L66/L68, scalar FP, registry S7/S9/S11, memory
lease S8, scoped callback scratch S14, root callback retention S15 and cached
multiblock tail reuse S17. It pins
every ordered patch, all upstream gitlinks, six Core build dependencies and
the exact final bytes/line endings of 3,562 FEX files and 64 adapter files.
The four formerly missing base/S9/S14 patches are included here. Keep this
directory, `patches/`, the helper and the ordinary build script together.
Patch attributes preserve their hash-bound bytes across Git checkouts.

The crash-fix steps are appended, never folded into historical base patches.
They reject a relocated mmap result when probing host VA width and allocate
both output registers before scaled RDTSC/RDTSCP unsigned division. The latter
reproduced the old SIGSEGV on Vivo for 25/85/400 percent and three Cycle Skip
modes; all seven corrected clock profiles execute successfully. The current
manifest marks gameplayAccepted=false. These component checks are not broad
playable, final APK or performance acceptance. Previously prepared source trees
remain unchanged and must not be repaired in place; use a new preparation root.

FEX starts at official FEX-2608 revision
`e869aa644a16e4332cdc15c1ea0b4d13d482385d`. The local custom-base delta is
applied as a patch, so restored Git HEAD honestly stays at that upstream
revision. The former private HEADs in `acceptedCustomHeads` describe source
provenance; they are not fabricated as commits. The adapter starts from its
complete empty-tree patch and intentionally has no fabricated Git history.

## Prepare and build

Use a **new** build workspace on a drive with sufficient free space. The
source helper verifies by default and never repairs/resets an existing tree.
Explicit source paths remain supported and are never patched automatically.
The ordinary builder no longer silently chooses sibling 8gen5 worktrees.

```powershell
New-Item -ItemType Directory F:/lsx4-build-gold
& ./tools/fex/build_android_fex_runtime.ps1 `
  -WorkspaceRoot F:/lsx4-build-gold `
  -PrepareGoldSources -FetchGoldSources -Jobs 2
```

If the SDK CMake is too old, pass `-CmakeExecutable` with a supported CMake
executable; CTest is selected beside it and Ninja still comes from the SDK.
For an offline source restore, replace `-FetchGoldSources` with
`-FexUpstreamSeed <existing-FEX-repository>`. The seed must contain the pinned
upstream commit and exact six submodule commits. Only Git objects are read;
its dirty worktree, index, branch and remotes are never changed. Fetch creates
independent repositories with no alternates or links back to the seed.

Filesystems that reject Git's metadata fsync can use the explicit
`-DisableRecipeGitFsync` workaround. This affects generated Git operations
only; exact source, patch, submodule, build snapshot and artifact SHA checks
remain mandatory. Prefer a filesystem supporting durable writes for archival
copies. The standalone helper's receipt records this option.

If preparation reaches fully restored sources but a dependency fetch fails,
the standalone helper can finish only missing/unborn dependencies:
`--complete-dependencies --upstream-seed <repository>` (or explicit `--fetch`).
It first verifies every restored source byte, file set, upstream HEAD and
gitlink. A populated checkout with a different HEAD or modified files is
rejected; nothing is reset, deleted or repatched. Pass `--disable-git-fsync`
explicitly on filesystems requiring that workaround; small fetches then stay
packed to avoid their unsupported loose-object durability path.
All restored repositories require their own local `.git` directory; redirected
metadata is rejected before any ready-checkout probe. Nested gitlinks declared
by a pinned dependency commit remain empty and are recorded with their exact
parent/child revisions in the source receipt.

Once prepared, run the same builder without the preparation/fetch/seed flags.
`-VerifyExisting` verifies the recipe and the normal runtime provenance and
freshness. It does not rebuild or adjust timestamps. As before, a normal
non-VerifyExisting build cleans its three generated build directories; the
builder rejects any such directory containing protected source roots.

Standalone source verification:

```powershell
python tools/fex/prepare_gold_fex_sources.py --output F:/lsx4-build-gold/gold-fex-sources
python tools/fex/test_source_recipe.py -v
```

The normal builder compiles Core, both adapter shared libraries and all four
Android smoke executables, runs host tests, and writes a fresh manifest under
the selected workspace. A source recipe or cold compile is not a gameplay or
FPS result. Do not replace a previously accepted device runtime until the
same built APK passes its affected playable and performance gates.

## Updating the recipe

Add a hash-bound ordered patch and update expected final file hashes/endings
only from reviewed accepted sources. Never relax the existing S15 updater's
exact preimage checks, change historical manifests, or insert an unrelated
driver SHA to impersonate an accepted capability route. Upstream/submodule
revision changes need a new cold build. Optional unsupported gitlinks remain
empty; they cannot silently contribute build inputs.
