# S8 shared-JIT memory-lease handoff

Incremental private-adapter patch on top of the S7 source snapshot. The current
Gold private adapter already contains it. Apply only to the recorded input
hashes; corresponding Gold outer ABI88 header/native/kernel changes are also
required. ABI layout/version remains 88; optional access bit 8 promises that
no executable-registry pin is held while the FEX generation owns exact code.

From Gold root:

    git apply --directory=build/l65/adapter-source tools/fex/patches/s8-shared-jit-memory-lease-handoff.patch

Validation: tests.test_fex_deferred_owner_handoff_execution executes production
CPUBackend ownership and complete-generation prune behavior; the host-mmap
execution test covers sustained mutex contention and lifetime revocation.
Rebuild all six adapter artifacts and freshly attest the unchanged FEXCore;
do not reuse the S7 manifest after applying this patch.
