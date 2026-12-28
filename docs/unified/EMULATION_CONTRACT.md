# LSX4 emulation contract: one emulator for Android and iOS

Status 2026-11-21 (ART). Binding for every change to the emulation core, per-title data and
optimisations on either platform. Companion files:

* `docs/unified/BACKEND_DIVERGENCE.md`: generated measure of how far the two core copies differ
  (`python tools/unified/backend_contract.py report <funnel-arm checkout>`).
* `docs/unified/RUNTIME_KNOBS.md`: generated list of runtime switches each tree reads.
* `docs/unified/FUNNEL_ARM_CONVERGENCE.md`: base, direction and merge plan of the two funnel-arm copies.
* `docs/PLATFORM_DIVERGENCES.md`: every user-visible difference (UI and data).
* `docs/HOST_CONTRACT.md`: what the shared UI asks of each app.

The goal: a fix or optimisation made while bringing a game up on one platform reaches the other
platform by construction, and the only code that may differ is a small, named set of platform
seams. Below the seams the two platforms really are different (CPU JIT memory rules, GPU and
driver, OS services); above them there is one emulator.

## 1. Layers

From the game down to the hardware. *Shared* means one behaviour for both platforms; the
numbers are from the reports of 2026-11-21.

| Layer | What | Where | State today |
|---|---|---|---|
| L0 Title data | Per-title presets, CPU profiles, patches, tested lists | `shared/catalog/` (`presets/`, `patches/`, `optimizations/`, `compatibility/`) | Shared data, generated into both apps and checked by `catalog.py check` |
| L1 Settings → core | UI settings, managed optimisations, CPU profile, render scale, guest CPU backend | Flutter `ui/`; runtime entry points in `native_runtime_api.cpp` | Shared UI; 21 managed option ids identical everywhere (`backend_contract.py check`); CPU profile resolver shared (`cpu_tuning.h`, GameDB export) |
| L2 Loader and HLE | ELF loading, linker, kernel/libc/system libraries, fibers, threads | funnel-arm `core/`, `core/libraries/` | Same logic; drift in thread/sync files (semaphore, pthread, event_flag) |
| L3 CPU | x86-64 decode → IR → AArch64 JIT; retiring execution core (interpreter and semantic fallback); tiers; FEX as the alternative guest backend | `src/executor/dynamic_translation/`, `fex_backend_*` | 91 of ~95 translation files byte-identical; drift concentrated in `retiring_execution_core.cpp` (286 hunks, 51 platform, 235 drift) |
| L4 GPU front end | PM4 command processor (Liverpool), page manager, buffer and texture caches, tiling | funnel-arm `video_core/amdgpu`, `buffer_cache`, `texture_cache`, `page_manager.cpp` | Same logic behind "mobile" branches; GPU conflicts listed in FUNNEL_ARM_CONVERGENCE |
| L5 Shader recompiler | GCN → IR → SPIR-V | funnel-arm `shader_recompiler/` | Shared; driver needs expressed as capability quirks |
| L6 Vulkan renderer | Rasterizer, pipeline cache, scheduler, presenter | funnel-arm `video_core/renderer_vulkan/` | Branches on `CapabilityProfile` (`vk_capability_profile.h`), same enums on both sides with small gaps (§3 S5) |
| L7 Driver / GPU | Android: Adreno (Qualcomm, Turnip, imported Mesa), Mali, Xclipse (RADV), PanVK. iOS: MoltenVK → Metal on Apple GPU | — | Platform by nature |
| L8 OS services | Presentation surface, audio output, input, thread placement and QoS, performance hints, storage, process model | app hosts + funnel-arm `sdl_window`, `audio`, `videoout` | Platform by nature |

## 2. Where the two copies stand

Two copies of the core exist for historical reasons: `src/executor` + the `funnel-arm` submodule
(Android) and `ios/src/executor` + `ios/funnel-arm` (iOS, forked on 2026-09-02, funnel-arm
`9274a005`). The iOS port mostly widened Android code paths to "mobile":

* iOS funnel-arm: 1472 conditionals name both platforms (`__ANDROID__ || LSX4_APPLE_RUNTIME`), 318
  Apple only, 625 Android only. The Android copy writes the same mobile branches as
  `__ANDROID__` (2331 conditionals).
* Executor: 112 identical files, 4 differ only in line endings, 23 differ, 244 Android only (the
  PS5 desktop path), 9 iOS only (Apple signal and code-range headers, the PS1 package helper).
* Runtime switches: 224 shared by both executors (4 Android only, 6 iOS only); 230 shared by both
  funnel-arm copies, 54 iOS only (the GPU optimisations made on iPhone for TLOU, Bloodborne and
  GoW III: async readback, eager submit, depth-prepass elision, retained uploads, readback
  batching statistics), 2 Android only.

So most differences are not platform differences at all: they are work done on one side that
never reached the other (drift). Drift is what this contract removes.

## 3. The thin layer: the only places allowed to differ

Everything not listed here is shared behaviour. A difference outside these seams is drift and
must be ported (§6).

| Seam | Android | iOS | Shared contract above the seam |
|---|---|---|---|
| S1 Build macros | `__ANDROID__` | `LSX4_APPLE_RUNTIME`, `__APPLE__` | "Mobile vs desktop" is one decision (`LSX4_MOBILE`, step 3 of §7); platform macros only inside S2–S9 |
| S2 Executable memory (JIT) | RWX / dual mapping in the app process | `MAP_JIT` arena (`apple_code_arena_`), JIT only when the OS allows it (JIT helper / debugger); No-JIT builds run the retiring core as interpreter | `code_memory.h`, `NativeSegmentDepot::CommitCode`; one code layout and one block cache |
| S3 Faults and signals | `ucontext` / `sigaction` | `native_signal_context.h`, `apple_signal_code_ranges.h` | Fault classification, exact guest faults, HLE re-entry |
| S4 Host CPU features | `getauxval(HWCAP)` | `sysctl hw.optional.arm.FEAT_*` (`DetectAppleHostIsaProfile`) | `HostIsaProfile`: the JIT only consults features (FlagM, RCPC, SVE2, LSE …), never the platform; managed options 16–18 force them |
| S5 GPU and driver | `GpuCompatibilityRoute` for Mali / Adreno × Qualcomm / Turnip × exact builds; families PanVK, RADV | Family `MoltenVk`, no explicit route (runs on `PortableDefault`) | `CapabilityProfile` + `CapabilityQuirk`: renderer code reads quirks, never device names or title ids |
| S6 Presentation | `ANativeWindow`, Vulkan WSI, Android frame pacing | `CAMetalLayer` through MoltenVK | Presenter policy (vsync, frame interval, upscaler choice) |
| S7 Audio output | AAudio / OpenSL backend | AudioUnit / AVAudioSession | AudioOut HLE and mixing (managed option 11) |
| S8 Thread placement | Core affinity, ADPF performance hints (option 15), OEM performance mode | QoS classes; guest worker budget 6 on six-core iPhones (`cpu_tuning.h`) | Guest thread model, worker admission (`max_guest_workers`), scheduler |
| S9 Storage and process | Separate `:game` process, shared/app storage, SAF pickers | Single process, app container, Files / LocalDevVPN for JIT | Game folder layout (`eboot.bin`, `sce_sys`), saves, caches |
| S10 Settings storage | SharedPreferences | UserDefaults | `HOST_CONTRACT.md` keys; managed option ids (§4.1) |

## 4. Mapping tables

### 4.1 Settings → core (managed optimisations)

One id per option in five places: `managed.json` `nativeOption`, Android
`RuntimeBridge.MANAGED_OPTIMIZATION_*`, the runtime switch in both executors and the iOS disable mask
(bit = id). `tools/unified/backend_contract.py check` fails when they disagree; Android `preBuild` runs it.

| Id | Option | Subsystem | Platforms (managed.json) |
|---|---|---|---|
| 1 | arm_gpu_fast_path | `Config::setManagedGpuFastPath` | both (TLOU and GoW III presets turn it off on iOS, AGX) |
| 2 | coarse_fragment_2x2 | renderer | both |
| 3 | disable_vk_robustness | renderer | both |
| 4 / 5 | tiered_jit / jit_trace_compilation | `Executor::Jit::ConfigureTieredJit` | both |
| 6 / 12 | limit_anisotropy_2x / force_anisotropy_1x | sampler policy | both (one tri-state setting) |
| 7 | readback_batching | renderer | both |
| 8 | vulkan_driver_calls | renderer | both |
| 9 | async_pipeline | pipeline cache | both |
| 10 | adaptive_mobile_gpu | `VideoCore::SetManagedMobileGpuOptimization` | both |
| 11 | audio_simd | AudioOut | both |
| 13 | fast_guest_memory | JIT | both |
| 14 | relaxed_fp_fusion | JIT | both |
| 15 | android_performance_hint | ADPF (S8) | Android |
| 16–18 | host_flagm / host_sve2 / host_rcpc | `HostIsaProfile` overrides (S4) | both |
| 19 | guest_spin_wait_event | JIT / HLE | both |
| 20 / 21 | fsr / rcas | mobile upscaler | iOS here, Android on its Graphics page (D-24) |

A new optimisation that users can switch gets the next id in all five places in the same change.

### 4.2 Per-title data

| Data | Source | Consumed by |
|---|---|---|
| Setting defaults per title and platform | `shared/catalog/presets/titles.json` | Android `GameProfileSettings.titleDefaults()`, iOS managed masks, shared per-game pages |
| CPU profiles | `presets/cpu-base.xml` + `presets/cpu-extra/` → Android GameDB resolver → iOS `CpuProfiles/*.ini` | `cpu_tuning.h` on both |
| Game patches | `shared/catalog/patches/` | both apps (generated) |
| Tested lists | `shared/catalog/compatibility/` | shared Compatibility page |

A column per platform is allowed only where a seam requires it (for example the AGX crash with
option 1 on iOS); the reason is written next to the value.

### 4.3 GPU: capability routes and quirks

Renderer workarounds are `CapabilityQuirk` bits resolved once per device into the
`CapabilityProfile`. Every quirk has a status for each driver family:

| Family | Android | iOS |
|---|---|---|
| Qualcomm proprietary (Adreno 750 / 840 / other) | route exists | — |
| Mesa Turnip (Adreno, exact builds) | route exists | — |
| Arm proprietary (Mali) | route exists | — |
| Mesa PanVK, Mesa RADV (Xclipse) | family exists (Android only) | — |
| MoltenVK on Apple GPU | — | family exists, **no route yet**: add `AppleGpuMoltenVk` so Apple policies stop living in `PortableDefault` |

Quirks present in one copy only (to carry over or to mark not applicable):
`TimelineWaitMinimumMillisecond`, `LowerWideningU32MadToU32` (Android only);
`SkipEmptyDirectDispatch` (iOS only).

### 4.4 Runtime switches

`RUNTIME_KNOBS.md` lists every environment switch per tree. A switch read by one tree only is
either a seam (its name says Apple or Android) or a change not yet carried over; the 54 iOS-only
funnel-arm switches are the first candidates for Android (§6, step 1).

## 5. Playability transfer contract

When a title becomes Playable on one platform, or a frontier is closed on the way there (boot,
menu, first frame, gameplay, FPS target), the same change set is made to work on the other
platform. This section is the procedure; the result is recorded per title.

### 5.1 Classify every change

| Kind | Examples | Rule |
|---|---|---|
| Guest semantics | instruction semantics, HLE function behaviour, PM4 packet, shader translation, tiling | Shared code, no platform guard. If history put it under `__ANDROID__`, use the mobile guard. It works on the other platform by construction once the trees are one; until then it is ported in the same week. |
| Title policy | per-title defaults, CPU profile fields, patches | Shared data (§4.2). Platform columns only with a seam reason. |
| Capability policy | barrier, robustness, subgroup, format or memory workaround for a driver | A `CapabilityQuirk` keyed by route / family / build. The change states the quirk's status for every family in §4.3, including MoltenVK: *needed*, *not needed* (with the reason) or *unknown → test on the other platform*. |
| Seam | JIT memory, signals, host features, presentation, audio, thread placement, storage | Only inside S2–S10. The interface above the seam stays identical. |
| Optimisation | anything that changes speed but not results | §5.3 |

### 5.2 Carry it to the other platform

For each title the transfer record (`docs/unified/templates/TITLE_TRANSFER.md`) lists:

1. The commits or files of the change and their kind (5.1).
2. For guest-semantics changes: the corresponding place in the other copy (`BACKEND_DIVERGENCE.md`
   shows whether the file is identical, differs only by drift, or has a seam).
3. Data entries added or changed (title preset, CPU profile, patches) and their platform columns.
4. Quirks and their per-family status; for *unknown*, the test to run on the other GPU.
5. Runtime switches set for the title and whether the other tree reads them.
6. Evidence on the second platform with the same measures as the first: boot, menu, N minutes of
   gameplay at the same place, FPS samples, no regression on the regression-contract titles
   (Bloodborne, The Last of Us, God of War III, Islets; AGENTS.md rules for serial measurement).
7. Result: *Playable on both*, or *Playable on A, blocked on B by <seam or quirk>* with the open item.

A title is not reported as done until 7 is written for both platforms. The shared compatibility
data keeps the result per platform so the UI never claims more than was measured.

### 5.3 Optimisations

* An optimisation is either guest-neutral (scheduling, caching, batching, avoiding work) or tied to
  a seam (driver behaviour, memory type, thread placement).
* Guest-neutral optimisations are written once and enabled through a shared switch or managed
  option; on the platform where they were not measured they ship *off* until measured, then the
  default is decided from numbers on that platform.
* Seam-tied optimisations keep the shared interface and an implementation per platform; the
  record says what the equivalent on the other platform is (for example Android ADPF hints ↔ iOS
  QoS; Adreno readback batching ↔ MoltenVK readback batching).
* No optimisation may change guest results without a managed option that names the trade-off
  (as `relaxed_fp_fusion`, `fast_guest_memory` do).

## 6. Removing drift

Work through `BACKEND_DIVERGENCE.md` top down, one experiment per batch with a rollback anchor and
the regression contract on both platforms:

1. iOS → Android: the iOS-only GPU optimisations (54 switches) and the iOS-only JIT changes
   (indirect-edge fan-out, helper perf map, CALL/RET liveness) — they made TLOU and Bloodborne
   faster on iPhone and are guest-neutral.
2. Android → iOS: the PS5 desktop path (244 files), `TryGet` profile sampling and the Android-only
   translation changes; the 65 neutral and 30 cleanly merging funnel-arm files
   (FUNNEL_ARM_CONVERGENCE.md).
3. The 34 conflicting GPU files: move each platform choice into `CapabilityProfile` or a seam,
   keep one algorithm.

## 7. Path to one source tree

| Step | Result | Check |
|---|---|---|
| 0 (done) | Shared settings, data, strings and UI; managed option ids checked; divergence measured | `catalog.py check`, `merge_strings.py check`, `backend_contract.py check` in Android preBuild; `flutter test` |
| 1 | Drift ports §6.1–6.2 | drift lines in BACKEND_DIVERGENCE fall to zero for the ported files |
| 2 | GPU conflicts resolved into quirks and seams | funnel-arm "changed" lines only in seam files |
| 3 | `LSX4_MOBILE` replaces mobile uses of `__ANDROID__` / `LSX4_APPLE_RUNTIME` | conditionals outside seams name no platform |
| 4 | iOS builds from `src/executor` and the funnel-arm submodule (CMake on Mac, UNIFIED_FLUTTER phase 6); `ios/src` and `ios/funnel-arm` removed | both platforms build one commit |
| 5 | CI gate: a change to a shared file must keep both builds green and the regression titles at their FPS | — |

Until step 4 both copies exist, so §5 and §6 are done by hand and the reports show what is left.
