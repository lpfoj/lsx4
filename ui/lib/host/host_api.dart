import 'dart:typed_data';

abstract interface class HostApi {
  Future<HostInfo> info();

  Future<List<GameEntry>> games();

  Stream<HostEvent> events();

  Future<void> launch(String gameId);

  Future<Uint8List?> artwork(String gameId, {bool hero = false});

  Future<Uint8List?> platformGlyph();

  Future<Map<String, Object?>> preferences(Iterable<String> keys);

  Future<void> setPreference(String key, Object? value);

  Future<void> openNative(String route);

  Future<void> openUrl(String url);

  Future<void> markGame(String gameId, {required bool playable});

  Future<Map<String, Object?>> reportContext();

  Future<List<GameEntry>> hiddenGames();

  Future<void> restoreGame(String gameId);

  Future<void> setGameStatus(String gameId, ReportStatus status);

  Future<Map<String, String>?> secureSession();

  Future<void> setSecureSession(Map<String, String>? session);

  Future<Map<String, Object?>> settings(String scope, Iterable<String> keys);

  Future<void> setSettings(String scope, Map<String, Object?> values);

  Future<PatchState> patchState(String gameId);

  Future<void> setPatchState(
    String gameId, {
    bool? enabled,
    String? source,
    Map<String, bool>? checked,
    bool reset = false,
  });
}

class PatchState {
  const PatchState({
    this.enabled = true,
    this.canDisable = false,
    this.source = 'android',
    this.checked = const {},
  });

  factory PatchState.fromMap(Map<Object?, Object?> map) => PatchState(
    enabled: map['enabled'] as bool? ?? true,
    canDisable: map['canDisable'] as bool? ?? false,
    source: map['source'] as String? ?? 'android',
    checked: (map['checked'] as Map<Object?, Object?>? ?? const {}).map(
      (key, value) => MapEntry(key as String, value as bool),
    ),
  );

  final bool enabled;
  final bool canDisable;

  final String source;

  final Map<String, bool> checked;
}

class HostUnsupported implements Exception {
  const HostUnsupported(this.method);

  final String method;

  @override
  String toString() => 'HostUnsupported($method)';
}

class HostInfo {
  const HostInfo({
    required this.appVersion,
    required this.locale,
    this.capabilities = const {},
    this.buildDate,
  });

  factory HostInfo.fromMap(Map<Object?, Object?> map) => HostInfo(
    appVersion: map['appVersion'] as String? ?? '',
    locale: map['locale'] as String? ?? 'en',
    capabilities: {
      for (final name in (map['capabilities'] as List<Object?>? ?? const []))
        name as String,
    },
    buildDate: map['buildDate'] as String?,
  );

  final String appVersion;
  final String locale;

  final String? buildDate;

  final Set<String> capabilities;

  bool can(String capability) => capabilities.contains(capability);
}

enum ConsolePlatform {
  ps4('PS4'),
  ps5('PS5'),

  ps1('PS1'),
  psp('PSP');

  const ConsolePlatform(this.label);

  final String label;

  bool get retro => this == ps1 || this == psp;

  static ConsolePlatform ofTitleId(String id) =>
      id.toUpperCase().startsWith('PPSA') ? ps5 : ps4;
}

enum ReportStatus { unknown, playable, unplayable }

class GameEntry {
  const GameEntry({
    required this.id,
    required this.title,
    this.sizeBytes = 0,
    this.installed = true,
    this.observedFps,
    this.status = ReportStatus.unknown,
    this.hostPlatform,
  });

  factory GameEntry.fromMap(Map<Object?, Object?> map) => GameEntry(
    id: map['id'] as String,
    title: map['title'] as String? ?? map['id'] as String,
    sizeBytes: (map['sizeBytes'] as num?)?.toInt() ?? 0,
    installed: map['installed'] as bool? ?? true,
    observedFps: (map['observedFps'] as num?)?.toDouble(),
    status:
        ReportStatus.values.asNameMap()[map['status']] ?? ReportStatus.unknown,
    hostPlatform: ConsolePlatform.values.asNameMap()[map['platform']],
  );

  final String id;
  final String title;
  final int sizeBytes;

  final bool installed;

  final double? observedFps;
  final ReportStatus status;

  final ConsolePlatform? hostPlatform;

  ConsolePlatform get platform => hostPlatform ?? ConsolePlatform.ofTitleId(id);
}

sealed class HostEvent {
  const HostEvent();

  factory HostEvent.fromMap(Map<Object?, Object?> map) => switch (map['type']) {
    'libraryChanged' => const LibraryChanged(),
    'launchProgress' => LaunchProgress(
      map['gameId'] as String,
      map['status'] as String? ?? '',
    ),
    'launchEnded' => LaunchEnded(map['gameId'] as String),
    'overlay' => NativeOverlay(map['active'] == true),
    'status' => HostStatus(
      map['kind'] as String? ?? 'task',
      map['message'] as String? ?? '',
      map['busy'] == true,
    ),
    _ => const LibraryChanged(),
  };
}

class LibraryChanged extends HostEvent {
  const LibraryChanged();
}

class LaunchProgress extends HostEvent {
  const LaunchProgress(this.gameId, this.status);

  final String gameId;
  final String status;
}

class NativeOverlay extends HostEvent {
  const NativeOverlay(this.active);

  final bool active;
}

class HostStatus extends HostEvent {
  const HostStatus(this.kind, this.message, this.busy);

  final String kind;
  final String message;
  final bool busy;
}

class LaunchEnded extends HostEvent {
  const LaunchEnded(this.gameId);

  final String gameId;
}
