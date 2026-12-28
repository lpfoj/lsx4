# S17: published multiblock tail boundary

The decoder can copy a callable tail already published in the current generation into another compilation unit. It now checks the authoritative current GuestToHostMap under its read lock before decoding a non-root queued target. A hit is left as an existing external guest-RIP edge; no native pointer survives the scope. Runtime L1/L2 and their resize/miss statistics are untouched. Root, single-step root, AOT generation and cache-validation paths remain mandatory/unchanged.

This does not recycle old-generation native addresses, raise a budget, evict live code, or bypass strict invalidation. Already-decoded interior targets keep the existing splitting behavior. Later discovery of an outlined target never creates an internal label; original CALL lowering falls back to normal return dispatch when the return node is absent.

Run `python tools/fex/patches/apply_s17_cached_multiblock_tail.py` to inspect exact supported source SHA. `--apply --backup-dir <outside-Gold-durable-folder>` requires goldoptimized and atomically replaces only the matched Frontend.cpp after a verified backup. Other revisions are refused. The portable Gold recipe must append this patch and update its exact source manifest before a fresh build; earlier immutable S16 manifests remain historical.

Run `python -m unittest tests.test_fex_cached_tail_execution -v`. The test executes the changed production decision and unchanged shared-map, AddBranchTarget, unconditional/conditional/CALL lowering bodies against an evaluative IR sink. It covers lock release, zero/invalidated/reset maps, mandatory root, AOT/validation, backward/misaligned splits, visited returns and 32-bit wrap. This is not ARM signal execution or a live FPS claim.

Live motivation: Orc S16 15-second observer saw 2771 later immutable (root,length) records repeated from the earlier window (45.15%), with generation 23 to25 and about91.9% bracket coverage. This proves recompilation across resets, not how much this narrower within-generation tail rule removes. A/B gameplay and actual counters remain required.
