# Library recovery fixes

The shared Flutter launcher now serializes overlapping library reads and repeats a
read when another refresh arrives during it. An older result can no longer replace
a newer import result. Failed reads retain the previous library and offer a retry.
Late results after disposal are ignored. An optional platform-glyph failure no
longer interrupts launcher startup, and the header adapts to narrow displays.

These changes apply to Android and iOS. Tests cover overlapping notifications,
failed scans, startup recovery, disposal, portrait and landscape layouts, and a
280-pixel-wide viewport. Device testing remains pending, so the release candidates
are previews. No new game compatibility or performance result is claimed.

## Community issue review

| Platform | Finding | Status |
| --- | --- | --- |
| Android | Reports of missing imports and incomplete import progress | Existing copy progress is retained. Library refresh races and recovery are fixed in the shared launcher. |
| Android | A reported unsupported OnePlus device | The supplied screenshot shows Google Play availability, not a renderer crash. A GitHub APK provides a separate installation route. |
| Android | Older custom-driver import restrictions | Current imported-driver identification is broader than the old report. The separate hardware guard for the bundled driver is preserved. |
| iOS | A system file picker cannot select a pairing file or PKG | Existing direct pairing-file import and the local PKG selector are retained. The system-provider failure still needs device reproduction. |
| iOS | Built-in JIT inside LiveContainer | Extension-launch limitation remains; direct installation with the extension is the supported route. |
| iOS | BC4 format failure or a black screen in individual games | Unresolved without current native logs and device reproduction. A separate guest-entry error screenshot is not sufficient to establish the same cause. |

The review used text and locally retained full-resolution media. Personal data,
private chat exports and game content are excluded from the source repository.
CPU/JIT, GPU synchronization, memory policy, driver admission and game presets are
unchanged in these launcher fixes.
