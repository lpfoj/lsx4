# Host contract for the shared Flutter UI

Dart side: `ui/lib/host/host_api.dart` (`HostApi`), `ui/lib/host/channel_host.dart`.
Both hosts implement exactly this; anything a platform cannot do answers with a
`PlatformException` code `unsupported` and the UI hides the entry.

## Channels

| Channel | Kind | Direction |
|---|---|---|
| `app.lsx4/host` | MethodChannel | UI → host |
| `app.lsx4/host/events` | EventChannel | host → UI |

Android embeds the Flutter view in `MainActivity`, not a `FlutterActivity`, so the host wires the
engine's system channels itself: system Back goes to `NavigationChannel.popRoute` (the page stack
pops), and `SystemNavigator.pop` from the home page leaves the app the way the native launcher did
(`PlatformPlugin` delegate → `MainActivity.leaveLauncher`); the same plugin serves haptics and the clipboard.

## Methods

| Method | Arguments | Result |
|---|---|---|
| `info` | — | `{appVersion, locale, capabilities: [String], buildDate?}`; `appVersion` is the version the community and update feeds compare (iOS `CFBundleVersion`, Android `versionName`), `buildDate` ISO-8601 (iOS) |
| `games` | — | `[{id, title, sizeBytes, installed, observedFps?, status: unknown\|playable\|unplayable}]` |
| `launch` | `{id}` | starts the native game screen; progress comes as events |
| `artwork` | `{id, hero: bool}` | PNG/JPEG bytes from `sce_sys` (`icon0`, hero: `pic1`, `pic0`, `icon0`) or null |
| `platformGlyph` | — | iOS: white SF Symbol `apple.logo` PNG (about 96 px tall); Android: `unsupported` (the UI draws the robot) |
| `preferences` | `[key]` | `{key: value}` for keys that are set |
| `setPreference` | `{key, value}` | null value removes the key |
| `openNative` | `{route}` | opens a screen still rendered natively (list below) |
| `reportContext` | — | `{device, osVersion, sharing, executionMode?, hardware?}` for the shared report form; iOS adds execution mode and hardware (`GoldReportDevice`), Android sends what `PublicGameReport` sent |
| `hiddenGames` | — | iOS: `[GameEntry]` removed from the list but kept on the device (capability `settings.hiddenGames`) |
| `restoreGame` | `{id}` | iOS: puts a hidden game back (`LSX4GameRemoval.restoreToList`), then `libraryChanged` |
| `setGameStatus` | `{id, status: unknown\|playable\|unplayable}` | the user's mark from the game card status picker, no report flow (iOS `gold.status.<id>`, Android `GameCompatibilityRepository`) |
| `games` entries | — | `platform: ps4 \| ps5 \| ps1 \| psp` (Android; iOS omits it and the UI derives PS4/PS5 from the title id) |
| `markGame` | `{id, playable}` | hold-to-mark (4 s Unplayable, 5 s Playable): the host stores the mark. iOS (capability `markGame.nativeReport`) then opens its quick report, or says sending is off; otherwise the shared report form opens (Android) |
| `openUrl` | `{url}` | opens a plain https link (no user info) in the system browser; anything else answers `unsupported` |
| `secureSession` | — | community sign-in `{token, id}` or null. iOS: the existing Keychain item (service `<bundle id>.community`, account `session`); Android: `SecureSessionStore` (AES-GCM, Android Keystore) |
| `setSecureSession` | `{token, id}` or null | stores or clears the sign-in |
| `settings` | `{scope, keys}` | emulator settings stored in `scope` (`global` or `game:<TITLE ID>`), only keys that are stored; a game scope returns its overrides |
| `setSettings` | `{scope, values}` | writes several settings; a null value removes the key (a game then inherits) |
| `patchState` | `{game}` (catalogue id from `ui/assets/catalog/patches.json`) | `{enabled, canDisable, source: android\|community, checked: {patchId: bool}}` |
| `setPatchState` | `{game, enabled?, source?, checked?, reset?}` | stores patch choices; Android then rewrites the bundled patch files |

The HTTP side of the community (users, accounts, reports, Thanks, credits, updates)
lives in `ui/lib/community/` and is the same code on both platforms.

Capabilities used so far: `jitSetup`, `executionModes` (iOS), `vulkanDrivers`,
`crashReporting` (Android), `updateCheck` (iOS), and the import entries shown under
"+": `import.folder`, `import.pkg` (both platforms), `import.local` (iOS).
Settings entries: `settings.sharing` (iOS; Android with Firebase), `settings.hiddenGames`
(iOS), `settings.gameAudio`, `settings.moreOther` and `autoRotate` (Android).

### Settings storage

| Keys | iOS | Android |
|---|---|---|
| `managed_*`, global | `lsx4.managed.v1.global.<key>` | `lsx4_settings` / `<key>` |
| `managed_*`, `game:<ID>` | `lsx4.managed.v1.game.<ID>.<key>` | `lsx4_settings` / `game.profile.<ID>.<key>`, only keys `GameProfileSettings.isIndividualKey` accepts |
| other keys, global | UserDefaults `<key>` | `lsx4_settings` / `<key>` |
| patches | `IOSGamePatchStore` (`lsx4.gamePatches.v1.<game>.<source>.<patch>`) | patch `preferenceKey` in `lsx4_settings` (inverted patches stored inverted) |

Per-title defaults that sit between a game override and the global value (Android
`GameProfileSettings.TITLE_DEFAULTS`, iOS `LSX4_APPLE_MANAGED_DISABLE_MASK` in
`CpuProfiles/LocalLaunch`) are not returned yet; they move to `shared/catalog/presets`
before the per-game pages open from the game card.

## Library scan (next step)

`ui/lib/library/` reads `param.sfo` / `param.json` and merges game folders with the
Android duplicate rules (launchable, earlier root, icon, newer). It becomes the source of
`games` once a host answers `libraryRoots` → `[{path, folderMustMatchTitleId}]` and advertises
`library.roots`; until then both hosts keep scanning natively. Launch and import stay native.

## Events

`{type: 'libraryChanged'}`, `{type: 'launchProgress', gameId, status}`, `{type: 'launchEnded', gameId}`,
`{type: 'overlay', active}` (Android: a native page drawn over the home in the same window, the
render cache; the home then shows only its backdrop, like the native `setBackgroundOnly`),
`{type: 'status', kind, message, busy}` (Android: the native work line — PKG/folder import progress,
its result or error with `busy: false`, game removal; `kind` is `import`, `scan` or `task`. The home
shows it under the header, the result for 8 s; the library scan (`scan`) is not shown, the list is).

## Native routes during the migration

`themes`, `device`, `cache`, `compatibility`, `settings:graphics`, `settings:gpu` (Android),
`settings:cpu`, `settings:audio` (Android in-game audio), `settings:controls`,
`settings:sharing`, `settings:other` (Android extra switches), `settings:hidden` (iOS),
`settings:ps5`, `jitSetup` (iOS JIT builds), `settings` (the whole native settings, old launcher),
`report:<id>` (report form), `remove:<id>` (Android: confirm and delete; iOS: remove from list / delete files),
`gameSettings:<id>` (Android per-game SettingsActivity, capability `game.nativeSettings`; iOS PS5 titles,
capability `game.ps5Settings`), `report:<id>`, `import:folder`, `import:pkg`,
`import:local` (the Android free support item opens ko-fi with `openUrl`; the `goldOffer` route is no longer used).
A route disappears from this list when its screen is ported to `ui/`.

Rendered by `ui/` (`ui/lib/routes.dart`): `users` (all users, member profiles with
their reports), `thanks`, `bloggers`, `account` (sign in / register / sign out),
`settings` (root in the iOS order, language, menu audio, Other), `patches`,
`managedOptimizations`, `game:<id>` (game card).

## Preference keys

The UI uses neutral keys; each host maps them to the storage the native UI already
uses, so switching between the native and Flutter launcher keeps the user's choices.

| UI key | Type | iOS (UserDefaults) | Android (SharedPreferences) |
|---|---|---|---|
| `ui.layout` | int, `HomeLayout` index = iOS `GoldLayout` | `gold.layout` | `lsx4_library_layout` / `launcher_home_style_v1` — Android numbering differs, host converts (confirm while wiring) |
| `ui.theme` | int 0..13, `themeCatalogue` index | `gold.theme` | `lsx4_library_layout` / `launcher_home_theme_v1` (same indexes) |
| `ui.sort` | int, `LibrarySort` index | `gold.sort` | library sort key of the Android sort icon (confirm while wiring) |
| `ui.reverse` | bool | `gold.reverse` | as above |
| `ui.manualOrder` | comma-separated title ids | `gold.manualOrder` | Android manual order key (confirm while wiring) |
| `ui.language` | `en`, `ru`, `de`, `es`, `fr`, `zh`, `pt`, `pt-BR` | `ui_language` (`zh-Hans` ↔ `zh`) | `AppLocale` `app_language` (`zh-CN` ↔ `zh`) |
| `ui.music` | bool | `gold.music` | `home_menu_music_v1` |
| `ui.visualEffects` | bool, launch transition effects (Themes page, capability `themes.visualEffects`) | — | `theme_visual_effects_v1` |
| `ui.effects` | bool | `gold.effects` | `home_menu_sound_effects_v1` (host also updates the playing menu sounds) |
| `ui.autoRotate` | bool | — | `ui_auto_rotate_v1` (host re-applies the orientation) |
| `ui.showExecutionMode` | bool | `lsx4.showExecutionMode` | — |
| `community.sharing` | bool, public report sending (capability `sharing.reports`); off cancels uploads in flight | `lsx4.reportSharing.enabled.v1` | — |
| `diagnostics.crashReports` | bool, Firebase crash reports (capability `crashReporting`) | `lsx4.ios.crashReports.v1`, off by default; `crashReportingOptIn` identifies explicit consent | `Telemetry.enabled/choose` |
| `community.receipts` | map report id → delete token | `lsx4.publicReport.receipts` | SharedPreferences file `lsx4_public_report_receipts` |
| `community.reportGames` | map title id → report id | `lsx4.publicReport.games` | file `lsx4_public_report_games` |
| `ui.notes.<id>` | text | `gold.notes.<id>` | stored under the UI key |
| `ui.updateDismissed` | `version|releasedAt` of the last dismissed update | `lsx4.update.dismissed.v1` | — |
