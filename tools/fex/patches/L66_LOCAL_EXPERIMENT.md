# L66: event-stream-backed guest polling experiment

Default off. This is a private LSX4 experiment, not an upstream FEX contribution.
Use the pinned private build tree described in `L65_LOCAL_EXPERIMENT.md` and apply
`l66-event-stream-poll-fex.patch` as well. The L65 instrumentation need not be
enabled at runtime; L66 has an independent title marker and cache namespace.

The executor accepts `title-markers/CUSA03173/run-enable-event-stream-poll-ab`
only when its checked guest reader confirms all 18 bytes at `0x8021b8890`.
The core additionally requires `HWCAP_EVTSTRM` and emits WFE at that block's
entry, preserving the original comparisons, loads and branches. It refuses
deferred-interrupt blocks. No memory-order mode or resolution setting changes.

Verify startup `signature=1 configured=1`, then the one-time compiler proof
`files/runtime/event-stream-poll-compiled.txt` containing
`pc=8021b8890 emitted=1 evtstrm=1`. Remove the proof before an independent
emission test; an old file alone is not evidence of a new compilation.

The actual-JIT test `tools/fex/tests/l66_event_jit_smoke.cpp` executes 512
iterations with live flags. On POCO both paths returned the expected exit state:
755 us with `L66_DISABLE_TEST=1`, 65,364 us with event-stream waiting. This is
instruction behavior proof only. See the experiment journal for gameplay FPS.

`l66-perf-b1` was invalid because the signature reader required physical backing
for an executable mapping. The checked guest reader fixed that admission issue;
`l66-perf-b2` confirmed the production signature and compiler proof. No global
marker or automatic enabling is added. Neither build nor smoke success is an
acceptance claim.
