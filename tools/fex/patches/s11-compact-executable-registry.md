# S11 compact executable registry

Apply `s11-compact-executable-registry.patch` from the pinned adapter-source
directory after the S9 executable-registry rejection observer. This replaces
per-page duplicate block records with one immutable native extent indexed by
its first/last-page LCA. Keep the original arena and block-span capacities.

The existing failure observer's `refs`, `references_used`, and reference census
now count compact native records. `requiredPages` still reports covered granules
and checks the unchanged4096-page block limit. No ABI layout or bridge change.

Publication, signal Reader drain, copied pin/lease identity and retirement
remain enforced. No pressure eviction, skipped metadata, host reentry, logging
on success, device marker, title special case, resolution or runtime policy.

Tests extend the actual adapter executable_registry_tests.cpp with captured
Orc17/Buildest47-page extents, cross-level newest/compaction while another live
generation is pinned, concurrent first-level publication, and a seeded interval
oracle. Run `python -m unittest tests.test_fex_executable_page_index_execution`.
The ordinary/wide comparative benchmark is retained in the task scratch report;
it is not an FPS assertion. Existing eager arena initialization means reduced
occupied records must not be described as an RSS saving.
