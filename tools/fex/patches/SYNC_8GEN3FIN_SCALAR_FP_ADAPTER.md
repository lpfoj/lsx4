# 8gen3fin scalar FP adapter synchronization

Apply `sync-8gen3fin-scalar-fp-adapter.patch` inside `build/l65/adapter-source`
after the L65/L68 adapter patches. It supersedes L65's temporary ABI-80 scalar
callback disablement and requires the synchronized outer `src/executor`
ABI-88 header (scalar callback appended at offset80).

The restored block exactly matches the read-only source adapter at
`D:/LProj/PetProj/fex-adapter-cpu-hacks-8gen5-wt/src/fex_context_bridge.cpp`.
Only the null-checked optional callback gate and callback invocation change.
The host still selects this route by its title-scoped scalar-FP marker and
exact unary/binary f32/f64 metadata. No default marker is enabled here.

Keep both deferred-write publications and the guest-exit, controlled-failure
and context-epoch checks before installing any direct result. Acceptance
sets RAX/RDX/XMM1 to zero, replaces XMM0, and preserves the upper AVX halves.
Rejection uses the exact per-thread rejection cache and the original full-HLE
fallback, reusing the reconstructed XMM snapshot. Invalid disposition remains
fatal. The existing guest FPCR/depth guards and Mono-aware host boundary are
unchanged.

Rebuild the private adapter, bridge and smoke executables against the merged
outer headers, then reattest the manifest before APK packaging. Focused static
contracts validate wiring but do not replace the final device gameplay and
performance gates.

Validation: scalar-FP and direct-leaf existing contracts pass 6/6; resume-lease
contracts pass 10/11. The remaining old source-shape test hardcodes 12
`ResumeBridgeThunk` returns, while the pre-change disabled scaffold and the
restored block both contain 15. It is an existing stale static-count
expectation, not a new branch introduced by this patch. Tests were not edited.
`git apply --check -R` confirms this incremental patch reverses cleanly.
