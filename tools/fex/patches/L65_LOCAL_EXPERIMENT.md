# L65: cache-line-separated, release-ordered dirty flags

Experimental, default off. No 30 FPS or regression acceptance is claimed.
All maintained changes belong to `goldoptimized`; the historical FEX/adapter
worktrees remain unmodified. The patches are local LSX4 build inputs, not
upstream FEX contributions.

## Design

Reserve 16 GiB of virtual address space with `MAP_NORESERVE`, storing one dirty
byte every 64 bytes, indexed by guest VA bits 12..39. Only touched host pages
become resident. Different guest pages no longer share a shadow cache line.
Every instrumented guest store publishes an unconditional release byte store.
The consumer retains acquire/release exchange semantics; an optional acquire
load avoids exchanging already-clear flags. No TSO relaxation is introduced.

The optional `configure_v2(table, flags, stride_shift)` symbol must exist at all
three layers (loader, adapter, bridge/core). Missing support falls back to normal
checksums without publishing the table. Version 2 accepts only shift 6 and flags
3 (instrumentation plus string stores). It rejects null tables, stack exemption,
and repeat configuration. The translation cache has a distinct v2 namespace.

The first candidate fixed short cross-page stores. An actual-JIT test then
exposed that `Push`/`PushTwo` had no dirty instrumentation at all, independently
of v4's RSP exemption. These paths and `CacheLineZero` are covered in v2. The
host also forces a checksum after hot-page promotion discards its old baseline.

## Pinned build inputs

- FEX: `7bb1d17a65aec85569be8ab6e994656e8344d6f6` + `l65-cache-line-dirty-fex.patch`.
- Adapter: copy of `fex-adapter-cpu-hacks-8gen5-wt` at the recorded original
  revision + `l65-cache-line-dirty-adapter.patch`; preserve its ABI-80 baseline.
- Private source copies: `build/l65/fex-source`, `build/l65/adapter-source`.
- FEX dependencies: fmt, jemalloc_glibc, range-v3, rpmalloc, unordered_dense,
  xxhash at their pinned gitlink revisions, initialized inside the private copy.

From the goldoptimized root, after preparing those private copies and applying
the two patches:

```powershell
./tools/fex/build_android_fex_runtime.ps1 `
  -WorkspaceRoot "$PWD/build/l65" -RepoRoot "$PWD" `
  -FexSource "$PWD/build/l65/fex-source" `
  -AdapterSource "$PWD/build/l65/adapter-source" `
  -ExpectedFexCommit 7bb1d17a65aec85569be8ab6e994656e8344d6f6 -Jobs 5
```

Build PS4/PS5 executor targets, then assemble the APK with
`-Plsx4FexRuntimeManifest=<goldoptimized>/build/l65/.fex-2608-artifacts/android-api26-arm64/manifest.json`.
Do not commit between FEX attestation and APK packaging. After incremental core
changes, relink the adapter and smoke executables before reattesting: the
verifier requires every artifact newer than all its recorded source inputs.

## Opt-in and verification

The legacy root `run-enable-jit-dirty-pages-ab` enables instrumentation. Add
`title-markers/CUSA03173/run-enable-dirty-pages-cache-lines-ab` to select v2 and
`title-markers/CUSA03173/run-enable-dirty-pages-read-first-ab` for the clean-load
consumer. `run-diag-dirty-pages-audit-ab` forces full checksums and detects
unobserved changes; its FPS is not a performance result. Confirm the startup log
contains `configured=1`, `strideShift=6`, `stringOps=1`, `skipStack=0`.

`tools/fex/tests/l65_dirty_jit_smoke.cpp` is an ARM64 Android executable derived
from the adapter's MIT-licensed staged smoke. It takes the context-bridge DSO
path. Compile with C++20, Android API 26, include `src/executor` and the private
adapter's `src`, link `dl`, and supply FEXCore/bridge/libc++ via `LD_LIBRARY_PATH`.
It uses full host-signal ownership with leases restricted to immutable test
mappings, retaining the production strict-TSO alignment-fault handler.

The test passed on POCO: scalar widths 1/2/4/8, vector widths 16/32, stack writes
8/16, forward/backward REP, untouched flag padding, and live guest flags. It also
checks rejection of invalid strides, null tables, stack skip, and reconfiguration.
The test caught the missing Push path before the APK was installed.

Game audit and actual-frame A/B results are recorded in
`artifacts/opt-poco/CODEX_30FPS_20260905.md`. Keep the experiment disabled unless
both correctness and matched FPS gates pass. Passing the microtest alone does
not establish complete write coverage or playable behavior.
