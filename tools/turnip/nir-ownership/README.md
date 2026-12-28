# Reconstructed Turnip control and NIR ownership candidate

This source recipe starts from Mesa commit `da14d65e4499e66468094be52bff9ea0915a695e`, applies the recorded reconstructed D9-lineage platform/KGSL delta and Windows cross-build correction, then optionally applies the general NIR repair. It is **not a recovered exact historical D9 source tree**. Original D9 SHA `b0c0ea…` remains a separate identity.

The candidate repairs source ownership/use lists through `nir_src_rewrite`, invalidates metadata after inserting conditional control flow and refreshes producer divergence before linkage is gathered again. No shader opcode, guest title or failing shader is special-cased. The control has the original NIR function; both variants contain the same seven regression fixtures and test registration.

## Sources

Requirements: Python 3.13, Git, Windows VS 2022 developer environment and a complete LLVM host tool installation. `manifest.json` pins the complete upstream archive, ordered raw/normalized patch hashes, both canonical changed-file manifests, observed source closure and tool inputs. Mixed Windows line endings in the observed build are recorded; restored patch output is canonical LF.

Create the archive from a read-only upstream checkout containing the pinned commit, using `git archive da14d65e4499e66468094be52bff9ea0915a695e --output=<new>/mesa-upstream.tar`. The helper verifies both the archive SHA256 and its embedded commit. It performs no fetch, reset, clean or commit.

```powershell
python prepare_sources.py --prepare --archive F:/inputs/mesa-upstream.tar --variant candidate --output F:/new-turnip/source
python prepare_sources.py --variant candidate --output F:/new-turnip/source
python test_recipe.py -v
```

`--prepare` requires a nonexistent output. Choose `control` for the original NIR implementation. The original accepted source/build directories must not be used as output.

## Android build

Create a Python venv and install `requirements-build.txt`. Provide Android NDK r27c (27.2.12479018), WinFlexBison 2.5.25 and the exact official glslang release artifact recorded in the manifest. Exact compiler/tool binary hashes are checked. The glslang download URL is mutable upstream; its pinned archive SHA is the authority. A newer download is not silently substituted.

Run from the VS 2022 developer environment, or pass `--vcvars` pointing to its `vcvars64.bat`. The build helper prints a plan by default; add `--execute` for a fresh build:

```powershell
python build_android.py --source F:/new-turnip/source --build F:/new-turnip/android --variant candidate --ndk F:/deps/android-ndk-r27c --glslang F:/deps/glslang/bin/glslang.exe --winflex-dir F:/deps/winflexbison --venv F:/deps/mesa-venv --jobs 2
```

The recorded Meson options use KGSL, Android API26, `--wrap-mode=nofallback`, explicit `-lz` and static C++ runtime linking. Flex `--wincompat` is selected for a Windows target, not for the Android cross target. No application sources, private FEX state or devices are modified. The build helper never deletes/reconfigures an existing build.

The Android result is an ordinary new ELF with its own SHA and Build ID. Do not replace either identity constant with the historical D9 hash. Relocation/build paths and tool variations can change final bytes; a different rebuilt SHA requires a fresh exact identity review.

## Recorded validation

The actual Android pair reused 559 unchanged compiled objects and rebuilt precisely `nir_opt_varyings.c.o`, its archive and the driver. The candidate was then restored and relinked byte-identically to its original ELF. The 937 recorded source-closure files were unchanged except that one source while building control. Exported/imported dynamic symbol sets and eight NEEDED libraries matched across the pair.

The actual full host NIR suite passed 6,204 tests on the final candidate; all seven new fixtures passed. Earlier unchanged NIR load/store cases faulted, and intermediate candidates exposed the separately tested stale control-flow/divergence defects. The fixtures are ordinary Mesa tests: configure a host NIR build with `-Dbuild-tests=true -Db_ndebug=false`, build `src/compiler/nir/nir_tests`, then run it.

The application admission uses the RAW pair ELF identities, not the optional stripped copies:

- Control: `bc03f595ffb3bb394676af6661b3cd9dc454ed94611dd45b3c0422d22c39aae6`.
- Candidate: `9ed6abd2b1eb97dcf196938738ed4043fa6f34e0cc4bdfc1d121a5ae15fd79a0`.

Both retain Candidate policy state and the same existing marker/feature gates. The 32 MiB allocator block policy still requires the existing bounded-residency request. The default-off Bloodborne DMA diagnostic that explicitly names historical D9 is unchanged; keep its marker absent in this driver-pair comparison. Actual Vulkan device feature reports and game behavior require the separate live gate. No performance or playable acceptance is claimed by this recipe.
