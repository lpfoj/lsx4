# L68: private dense dirty tables

Default-off local experiment. No accepted performance or write-coverage claim.

Apply the local L65 FEX/adapter patches, L66 FEX patch, then the two
`l68-private-dirty-tables-*.patch` files. These are private LSX4 build inputs;
the original external FEX and adapter worktrees stay unchanged.

V3 reserves 32 dense 256 MiB byte tables (8 GiB virtual, demand-paged). Slot 0
receives host and REP-helper publications. JIT frames acquire distinct slots
1-31; after exhaustion they safely share slot 0. Slot assignment saturates and
never reuses a retired slot. The JIT loads its frame's pointer and release-writes
the page byte after a store, including short page tails and stack operations.

GpuComm consumes every slot before deciding whether to hash a page. It uses
acquire reads for clear bytes and acquire/release exchanges for set bytes. It
always checks all 32 slots, so a new thread cannot appear outside a sampled
active count. Existing CPU invalidation remains an independent reason to hash.
This changes metadata layout, not guest memory ordering or page contents.

The optional `configure_v3` symbol is required at all three ABI boundaries.
Only count 32 and flags 3 are accepted, before the first compilation. Old
adapters reject the mode; V2 padding and V3 private tables are mutually exclusive.

Enable root `run-enable-jit-dirty-pages-ab` plus
`title-markers/CUSA03173/run-enable-dirty-pages-private-tables-ab`.
Require startup `configured=1 stringOps=1 skipStack=0 strideShift=0 tableCount=32`.
The cache namespace suffix is `-dirty-v3-private32-release-all`.

The actual-JIT smoke `tools/fex/tests/l68_private_dirty_jit_smoke.cpp` checks
scalar/vector/page-tail/stack/REP writes, live flags, atomic address/output reuse,
the union of all tables, private-slot isolation, retired-slot non-reuse and
shared-slot overflow. It must pass before installing the APK. Game auditing is
still necessary: L65 retained unobserved changes that a layout change alone
does not prove resolved. An audit-disabled zero-miss counter proves nothing.

Build and attest using the private `build/l65` paths documented for L65. L68's
first executor also contains the default-off L67 ThinLTO build experiment's
code generation because it was built in that experiment's configured directory.
Control comparisons must account for this. Do not infer stable 30 FPS from a
microtest, boot success or a lower guest CPU utilization.

The first actual-JIT test failed on page 1: `xchg [rax],rax` lost its dirty
publication. The atomic emitter reused its address register for the result,
then marked that result as an address. The patch now preserves aliased addresses
for the release-store modes in all ten atomic emitters. It uses TMP1 where free;
CASPair saves one aligned host-stack slot because its original sequence uses
all scratch registers. Legacy V1 behavior is unchanged.

The corrected actual-JIT smoke passed on POCO, including xchg, lock xadd,
failed cmpxchg16b with live ZF, 36 guest-thread lifetimes, private slot isolation,
non-reuse, and overflow to slot 0. This is a reproduced and fixed instrumentation
bug; whether it explains the game's remaining audit misses is still unproven.
