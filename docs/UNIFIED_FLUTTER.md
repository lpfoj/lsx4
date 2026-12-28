# Shared Flutter launcher

`ui/` contains the Android and iOS launcher. The native hosts keep rendering, game
input, emulation, JIT setup and platform storage access. The shared interface talks
to them through the method and event channels in [HOST_CONTRACT.md](HOST_CONTRACT.md).
Intentional platform differences are listed in [PLATFORM_DIVERGENCES.md](PLATFORM_DIVERGENCES.md).

## Source layout

| Path | Purpose |
| --- | --- |
| `ui/` | Library, layouts, game details, settings and community pages |
| `android-app/` | Android host and game activity |
| `ios/LSX4iOS/` | iOS host, JIT helper and controls |
| `src/`, `funnel-arm/` | Android native runtime |
| `ios/src/`, `ios/funnel-arm/` | iOS native runtime |
| `shared/catalog/` | Shared compatibility, patches and presets |
| `shared/l10n/` | Shared translations |

Funnel and ATRAC9 are vendored at the matched source revisions recorded in
`third_party/vendor-sources.json`. Their licenses and attribution are retained.
Private build traces, games, saves, signing material and development history are
not part of this source snapshot.

## Check the interface

Use Flutter 3.47.7 and Dart 3.13.5:

```sh
cd ui
flutter pub get --enforce-lockfile
flutter analyze
flutter test
```

Generate shared tables after changing them:

```sh
python tools/unified/catalog.py generate
python tools/unified/merge_strings.py
```

The corresponding `check` commands must pass. Native runtime changes also need
the existing playable/performance and Vulkan regression checks.

## Android module

```sh
python tools/unified/build_flutter_modules.py android --flutter /path/to/flutter/bin/flutter --ui ui
```

This produces a release AAR repository under `ui/build/host/outputs/repo`.
The Android host consumes `app.lsx4.ui:flutter_release:1.0` by default. A release
job can set `--build-number` and use that same Maven version in its host recipe.
The free Android build uses `LSX4_EDITION=free`; the separate Gold distribution
must select `gold` explicitly and keep its existing application ID and feature gates.
The host still requires its native runtime, media and driver build inputs.

## iOS frameworks

Run on a Mac:

```sh
python tools/unified/build_flutter_modules.py ios --flutter /path/to/flutter/bin/flutter --ui ui --output /path/to/frameworks
```

The helper copies the SDK's standard module metadata if it is missing, then builds
unsigned release frameworks. Embed and sign the device slices with the iOS host.
The iOS interface keeps the full theme catalog of the previous iOS releases.
Its native game surface, controls, JIT extension and settings remain native.

Firebase is optional. Without its SDK, the iOS host omits the crash-reporting
capability. A distribution that includes it must retain the native transport,
the registered app configuration and explicit user consent. The iOS preference
defaults to off; the Flutter interface uses the same stored setting and transport.

A Flutter framework or AAR is a launcher component, not a complete emulator app.
Distribution artifacts must record the native inputs they reuse and pass the
checks appropriate to the actual changes. Do not report UI compilation as gameplay
or performance evidence.
