# Shared launcher source update

Android 0.1.18 (version code 19) continues the released Flutter launcher. iOS
128.9956 is a preview of the shared launcher; it is not a new gameplay or FPS claim.
The public source snapshot is based on the stable unified tree, not the separate
experimental renderer branch. Public main history is retained.

## Validation

- 74 Flutter tests passed; Flutter analysis reports no issues.
- Android release unit tests, lint, assembly, ZIP integrity and signing checks passed.
  Its signing certificate matches 0.1.17. Of 16 native libraries, 15 are identical;
  only the compiled Dart UI library changed.
- iOS Swift overlay compilation, link, deep strict signature and IPA integrity passed.
  All 171 original native inputs, original frameworks and JIT extension are retained.
  Optional crash reports remain off by default. Existing memory-limit notices and
  per-game settings from 128.9955 are retained.
- Shared catalogs, localization generation, backend option IDs and the Vulkan
  capability guard passed. Catalog normalization does not change game profiles.
  The generated shared string table additionally includes an unused native memory
  notice; the referenced Flutter strings in the packaged modules are unchanged.
- Ordinary first-party code comments were removed with language-aware checks.
  Licenses, attributions, compiler directives and exact upstream snapshots are kept.
- Device UI navigation and new gameplay/performance measurements were not run.
  The iOS preview must pass device UI handoff, background/resume and game-return
  checks before becoming a recommended stable update. The existing stable release
  remains available. Discord channel history was not reviewed: bot setup is deferred.

## Build dependencies

`third_party/vendor-sources.json` records exact restored Funnel, LibAtrac9, fmt and
OpenAL source payloads. Generated build caches are omitted. Other submodules retain
their pinned revisions. No private source-repository history is merged.

## Artifacts

- Android APK SHA-256: `2b3057fc87349ccb36561853a58e10c63ba8e3f783745eb9d70b11792f8fea14`
- iOS preview IPA SHA-256: `76f22d0264b00dcadbd84bc45f56bce0a79ee30e11705fa023d69d1bf493f2b9`
