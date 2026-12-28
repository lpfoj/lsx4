import 'dart:async';
import 'dart:typed_data';

import 'host_api.dart';

class PreviewHost implements HostApi {
  PreviewHost({List<GameEntry>? games, this.capabilities = const {}})
    : _games = List.of(games ?? sampleGames);

  static const sampleGames = [
    GameEntry(
      id: 'CUSA03173',
      title: 'Bloodborne',
      sizeBytes: 31 << 30,
      observedFps: 30.2,
      status: ReportStatus.playable,
    ),
    GameEntry(
      id: 'CUSA00556',
      title: 'The Last of Us Remastered',
      sizeBytes: 58 << 30,
      observedFps: 30.0,
    ),
    GameEntry(
      id: 'CUSA01715',
      title: 'God of War III Remastered',
      sizeBytes: 38 << 30,
      observedFps: 31.7,
    ),
    GameEntry(
      id: 'PPSA28997',
      title: 'God of War Sons of Sparta',
      sizeBytes: 24 << 30,
    ),
    GameEntry(
      id: 'CUSA52139',
      title: 'Islets',
      sizeBytes: 1 << 30,
      observedFps: 59.99,
      status: ReportStatus.playable,
    ),
    GameEntry(
      id: 'CUSA25416',
      title: 'Ninja JaJaMaru Collection',
      sizeBytes: 1 << 29,
      installed: false,
    ),
  ];

  final List<GameEntry> _games;
  final Set<String> capabilities;
  final Map<String, Object?> _preferences = {};
  final StreamController<HostEvent> _events = StreamController.broadcast();
  final List<String> launched = [];
  final List<String> opened = [];

  @override
  Future<HostInfo> info() async =>
      HostInfo(appVersion: 'preview', locale: 'en', capabilities: capabilities);

  @override
  Future<List<GameEntry>> games() async => List.of(_games);

  @override
  Stream<HostEvent> events() => _events.stream;

  @override
  Future<void> launch(String gameId) async => launched.add(gameId);

  @override
  Future<Uint8List?> artwork(String gameId, {bool hero = false}) async => null;

  @override
  Future<Uint8List?> platformGlyph() async => null;

  @override
  Future<Map<String, Object?>> preferences(Iterable<String> keys) async => {
    for (final key in keys)
      if (_preferences.containsKey(key)) key: _preferences[key],
  };

  @override
  Future<void> setPreference(String key, Object? value) async =>
      _preferences[key] = value;

  @override
  Future<void> openNative(String route) async => opened.add(route);

  @override
  Future<void> openUrl(String url) async => opened.add(url);

  final Map<String, bool> marks = {};

  @override
  Future<void> markGame(String gameId, {required bool playable}) async {
    marks[gameId] = playable;
    await setGameStatus(
      gameId,
      playable ? ReportStatus.playable : ReportStatus.unplayable,
    );
  }

  final List<GameEntry> hidden = [];

  @override
  Future<List<GameEntry>> hiddenGames() async => List.of(hidden);

  @override
  Future<void> restoreGame(String gameId) async {
    final index = hidden.indexWhere((game) => game.id == gameId);
    if (index >= 0) _games.add(hidden.removeAt(index));
    emit(const LibraryChanged());
  }

  Map<String, Object?> report = const {
    'device': 'Preview Phone',
    'osVersion': '1.0',
    'sharing': true,
  };

  @override
  Future<Map<String, Object?>> reportContext() async => report;

  @override
  Future<void> setGameStatus(String gameId, ReportStatus status) async {
    final index = _games.indexWhere((game) => game.id == gameId);
    if (index < 0) return;
    final game = _games[index];
    _games[index] = GameEntry(
      id: game.id,
      title: game.title,
      sizeBytes: game.sizeBytes,
      installed: game.installed,
      observedFps: game.observedFps,
      status: status,
      hostPlatform: game.hostPlatform,
    );
  }

  Map<String, String>? session;

  @override
  Future<Map<String, String>?> secureSession() async => session;

  @override
  Future<void> setSecureSession(Map<String, String>? value) async =>
      session = value;

  final Map<String, Map<String, Object?>> stored = {};

  @override
  Future<Map<String, Object?>> settings(
    String scope,
    Iterable<String> keys,
  ) async {
    final values = stored[scope] ?? const {};
    return {
      for (final key in keys)
        if (values.containsKey(key)) key: values[key],
    };
  }

  @override
  Future<void> setSettings(String scope, Map<String, Object?> values) async {
    final target = stored.putIfAbsent(scope, () => {});
    values.forEach(
      (key, value) => value == null ? target.remove(key) : target[key] = value,
    );
  }

  final Map<String, PatchState> patches = {};
  bool patchesCanDisable = true;

  @override
  Future<PatchState> patchState(String gameId) async =>
      patches[gameId] ??
      PatchState(enabled: true, canDisable: patchesCanDisable);

  @override
  Future<void> setPatchState(
    String gameId, {
    bool? enabled,
    String? source,
    Map<String, bool>? checked,
    bool reset = false,
  }) async {
    final old = await patchState(gameId);
    patches[gameId] = PatchState(
      enabled: enabled ?? old.enabled,
      canDisable: old.canDisable,
      source: source ?? old.source,
      checked: {if (!reset) ...old.checked, ...?checked},
    );
  }

  void emit(HostEvent event) => _events.add(event);
}
