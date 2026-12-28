# S15: root callback code-generation lifetime

Long-lived guest worker entries use `RunGuestCallback`. Their synthetic callback
reference stays at1 until the worker returns, even though no native JIT caller
is suspended below that root entry. Previously every cache rotation copied its
old generation into `SignalHandlerCodeBuffers`. OrcSlayer S12 reached the forest
but accumulated generations14 to27 in48.2s with3.13GiB additional PSS and was
eventually killed by Android LOW_MEMORY. The registry admitted valid code;
this patch corrects the owner that kept all those generations alive.

## Contract

Preserve HandleCallback/CALLBACKRET, their real balanced reference counter,
guest RSP/callret stack, native return continuation, FP state and signal resume.
Add a per-CPUBackend retention floor, default0. It can become1 only for an
inactive-to-active root callback with `thunk_depth==0`; the core independently
requires the real counter and previous floor both0. This entry has no suspended
native JIT caller. Actual counter1 is ignored only for all-generations retention.
Nested callback/guest-signal references2 and3 still retain old generations.

The scoped floor surrounds the existing callback/resume loop inside S14's
scratch-read authority. RAII revokes it on normal, terminal, failure and C++
unwind exits. A denied nested acquisition cannot reset the parent's floor.
Recreated CPUBackend objects start at0. An unbalanced real counter is never
hidden or rewritten: after revocation it receives conservative retention again.
Existing complete-generation shared_ptr ownership and executable-registry
reader/pin/retirement protocols remain unchanged. No live-code eviction, cache
limit increase, new logger, device marker or title-specific behavior is added.

## Signal-window audit

Line numbers below refer to the exact post-S15 files produced by this patch.

- `build/l65/adapter-source/src/fex_context_bridge.cpp:5689`: root identity is
  acquired from record activity; `:5897` additionally requires no HLE thunk.
- `build/l65/fex-source/FEXCore/Source/Interface/Core/CPUBackend.cpp:320`:
  acquisition independently checks prior floor/counter; `:334` compares actual
  counter with the floor. This does not change any machine-visible counter.
- `build/l65/fex-source/FEXCore/Source/Interface/Core/Dispatcher/Dispatcher.cpp:495`
  increments before callback guest dispatch. `JIT/BranchOps.cpp:31` decrements
  during the existing CALLBACKRET after restoring the native stack.
- Before that increment and after that decrement there is no suspended root
  JIT caller. A pending guest handler runs through ordinary
  `ExecuteGuestCallbackWithSignalResume` at bridge`:6669`; its HandleCallback
  increments before compiling/executing guest code. Nested scopes leave the
  already-active root floor intact. Delivery within the root body reaches2.
- Bridge`:4506` keeps the root scope active through ThreadStop/ExecuteThread
  signal resumption instead of pushing a second callback. Terminal frame unwind
  remains unchanged at`:4538`. The scope ends before the post-call signal drain.
- Raw `HandleHostSignal` at`:7315` classifies/captures faults; deferred native
  TSO handling at`:2256` calls HandleUnalignedAccess at`:2437`, not CompileRIP.
  The adapter's sole explicit CompileRIP loop is seed prewarm at`:3325`, invoked
  by mapped entry at`:6002` before record activity, outside this callback scope.
  HLE module initializers that execute guest code enter nested HandleCallback.
- Core `CPUBackend.cpp:347` retains the existing CheckCodeBufferUpdate handoff;
  `SharedCodeBufferManager.cpp:271` only releases a whole generation after every
  segment loses external owners. Genuine suspended callbacks retain those
  owners. Ordinary HLE-call and current-generation ownership remain intact.

The alternative of routing root returns through HLT was rejected. FULL-SIGNAL
does not enable ExitOnHLT; no new signal classifier or fault bypass is introduced.

## Exact restoration from Gold

The private `build/l65` trees are ignored by git. This checked-in patch therefore
must travel with the branch, its updater and the execution test. It expects the
S14 bridge and the already retained-generation-aware FEX core. Do not blindly
apply it to another FEX revision or a changed bridge.

From a restored Gold checkout, first inspect all three input/output hashes:

```powershell
python tools/fex/patches/apply_s15_root_callback_retention.py
```

Default is read-only. To apply after source review and after other builds have
released their source freeze:

```powershell
python tools/fex/patches/apply_s15_root_callback_retention.py --apply --backup-dir "$env:USERPROFILE/lsx4-backups/s15-root-retention"
python -m unittest tests.test_fex_root_callback_retention_execution -v
```

The updater requires branch `goldoptimized`, checks the patch SHA and exact
source SHA for all three files, applies exact-context hunks in memory, checks
the expected output SHA, verifies complete backups, then writes completed
temporary files and replaces each target atomically. All input verification
finishes before the first replacement. A retry accepts exact already-applied
files; foreign or concurrently changed bytes cause refusal. It does not modify
files beyond the three named paths. Backups and an apply receipt remain at the
explicit backup directory. The bundle can be validated without device access.

The external F drive on the validation host rejects FlushFileBuffers with
Win32 error483. That run retains an fsync-backed master on C and a complete
SHA-verified mirror on F, made before replacing sources. The updater itself
does not ignore fsync errors; source replacements still require a successful
flush. Choose the durable backup location accordingly.

The host test compiles the actual core methods, original complete-generation
prune, bridge RAII scope and its actual eligibility expression. It covers42
root generations, nested depths2/3, pending/resumed callback transitions,
pre/post-dispatch windows, denied nested scopes, terminal/error/exception
cleanup, and fresh-context initialization. These are executable ownership and
counter tests, not native ARM signal integration. Rebuild matched FEXCore and
adapter/bridge, refresh the source/runtime manifest and cache identity, then
run a real scene/return/signal gate. FEXCore's changed class layout means that
mixing a new bridge with an old core is not supported. Public backend ABI88,
guest shader-cache format and resolution are unchanged. No FPS improvement is
claimed until measured; repeated guest-RIP compilation remains a separate issue.

S15 link correction: the two new Core entry methods carry the existing
`FEX_DEFAULT_VISIBILITY` annotation. Core is built with hidden visibility, so
these methods must cross the ELF boundary to the adapter. The focused Android
test compiles the actual declarations and method bodies into a hidden-default
shared object, links a second caller shared object with `--no-undefined`, checks
both dynamic symbols, and proves that removing the annotations rejects both
calls. Internal retention policy and public ABI88 are unchanged.
