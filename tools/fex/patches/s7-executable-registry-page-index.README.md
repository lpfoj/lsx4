S7 private adapter patch, relative to build/l65/adapter-source. Includes exact per-mapping page heads, unchanged generation/pin/publication contract, BSS-preserving initialization, and executable registry regression coverage. ABI88 and FEXCore sources are unchanged.

Apply only to the recorded before hashes. From Gold root: git apply --directory=build/l65/adapter-source tools/fex/patches/s7-executable-registry-page-index.patch

The current private adapter already contains this patch. Build attestation is recorded under F:/lsx4-transfer/20260905-gold/builds/s7-fex/.fex-2608-artifacts/android-api26-arm64/manifest.json; final build/test report is work/frontier-sweep/S7_BUILD_READY.md in the Codex workspace.
