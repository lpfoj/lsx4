# lsx4_ui

Shared LSX4 launcher UI for the Android and iOS hosts. Start with
`docs/UNIFIED_FLUTTER.md`, `docs/PLATFORM_DIVERGENCES.md` and `docs/HOST_CONTRACT.md`.

* Strings: run `python tools/unified/merge_strings.py` after changing Android `strings.xml`
  or the iOS string tables; it rewrites `assets/l10n/strings.json`.
* Gold build: `--dart-define=LSX4_EDITION=gold`.
* Preview a platform variant: `--dart-define=LSX4_PLATFORM=ios|android`.
* Tests: `flutter test` (uses `PreviewHost`, no device needed).
