import 'package:flutter/services.dart';

import 'host_api.dart';

class ChannelHost implements HostApi {
  ChannelHost({
    this.methodChannel = const MethodChannel('app.lsx4/host'),
    this.eventChannel = const EventChannel('app.lsx4/host/events'),
  });

  final MethodChannel methodChannel;
  final EventChannel eventChannel;
  late final Stream<HostEvent> _eventStream = eventChannel
      .receiveBroadcastStream()
      .map((event) => HostEvent.fromMap(event as Map<Object?, Object?>));

  Future<T?> _call<T>(String method, [Object? arguments]) async {
    try {
      return await methodChannel.invokeMethod<T>(method, arguments);
    } on PlatformException catch (error) {
      if (error.code == 'unsupported') throw HostUnsupported(method);
      rethrow;
    } on MissingPluginException {
      throw HostUnsupported(method);
    }
  }

  @override
  Future<HostInfo> info() async =>
      HostInfo.fromMap(await _call<Map<Object?, Object?>>('info') ?? const {});

  @override
  Future<List<GameEntry>> games() async => [
    for (final game in await _call<List<Object?>>('games') ?? const [])
      GameEntry.fromMap(game as Map<Object?, Object?>),
  ];

  @override
  Stream<HostEvent> events() => _eventStream;

  @override
  Future<void> launch(String gameId) => _call<void>('launch', {'id': gameId});

  @override
  Future<Uint8List?> artwork(String gameId, {bool hero = false}) =>
      _call<Uint8List>('artwork', {'id': gameId, 'hero': hero});

  @override
  Future<Uint8List?> platformGlyph() async {
    try {
      return await _call<Uint8List>('platformGlyph');
    } on HostUnsupported {
      return null;
    }
  }

  @override
  Future<Map<String, Object?>> preferences(Iterable<String> keys) async =>
      (await _call<Map<Object?, Object?>>('preferences', keys.toList()) ??
              const {})
          .map((key, value) => MapEntry(key as String, value));

  @override
  Future<void> setPreference(String key, Object? value) =>
      _call<void>('setPreference', {'key': key, 'value': value});

  @override
  Future<void> openNative(String route) =>
      _call<void>('openNative', {'route': route});

  @override
  Future<void> openUrl(String url) => _call<void>('openUrl', {'url': url});

  @override
  Future<List<GameEntry>> hiddenGames() async => [
    for (final entry in await _call<List<Object?>>('hiddenGames') ?? const [])
      GameEntry.fromMap(entry as Map<Object?, Object?>),
  ];

  @override
  Future<void> restoreGame(String gameId) =>
      _call<void>('restoreGame', {'id': gameId});

  @override
  Future<Map<String, Object?>> reportContext() async =>
      (await _call<Map<Object?, Object?>>('reportContext') ?? const {}).map(
        (key, value) => MapEntry(key as String, value),
      );

  @override
  Future<void> setGameStatus(String gameId, ReportStatus status) =>
      _call<void>('setGameStatus', {'id': gameId, 'status': status.name});

  @override
  Future<void> markGame(String gameId, {required bool playable}) =>
      _call<void>('markGame', {'id': gameId, 'playable': playable});

  @override
  Future<Map<String, String>?> secureSession() async =>
      (await _call<Map<Object?, Object?>>('secureSession'))
          ?.map((k, v) => MapEntry(k as String, v as String));

  @override
  Future<void> setSecureSession(Map<String, String>? session) =>
      _call<void>('setSecureSession', session);

  @override
  Future<Map<String, Object?>> settings(
    String scope,
    Iterable<String> keys,
  ) async =>
      (await _call<Map<Object?, Object?>>('settings', {
                'scope': scope,
                'keys': keys.toList(),
              }) ??
              const {})
          .map((key, value) => MapEntry(key as String, value));

  @override
  Future<void> setSettings(String scope, Map<String, Object?> values) =>
      _call<void>('setSettings', {'scope': scope, 'values': values});

  @override
  Future<PatchState> patchState(String gameId) async => PatchState.fromMap(
    await _call<Map<Object?, Object?>>('patchState', {'game': gameId}) ??
        const {},
  );

  @override
  Future<void> setPatchState(
    String gameId, {
    bool? enabled,
    String? source,
    Map<String, bool>? checked,
    bool reset = false,
  }) => _call<void>('setPatchState', {
    'game': gameId,
    'enabled': ?enabled,
    'source': ?source,
    'checked': ?checked,
    if (reset) 'reset': true,
  });
}
