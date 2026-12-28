import 'package:flutter/foundation.dart';

import '../host/host_api.dart';

class ScopedSettings extends ChangeNotifier {
  ScopedSettings({
    required this.host,
    required this.scope,
    required this.keys,
    this.titleDefaults = const {},
  });

  static const global = 'global';

  static String game(String titleId) => 'game:${titleId.toUpperCase()}';

  final HostApi host;
  final String scope;
  final List<String> keys;

  final Map<String, Object?> titleDefaults;
  Map<String, Object?> _own = const {};
  Map<String, Object?> _global = const {};
  bool loaded = false;

  bool get isGame => scope != global;

  Future<void> load() async {
    _own = await host.settings(scope, keys);
    _global = isGame ? await host.settings(global, keys) : _own;
    loaded = true;
    notifyListeners();
  }

  Object? value(String key) {
    if (_own.containsKey(key)) return _own[key];
    if (isGame && titleDefaults.containsKey(key)) return titleDefaults[key];
    return _global[key];
  }

  bool overridden(String key) => isGame && _own.containsKey(key);

  Future<void> set(Map<String, Object?> values) async {
    await host.setSettings(scope, values);
    final own = Map.of(_own);
    values.forEach(
      (key, value) => value == null ? own.remove(key) : own[key] = value,
    );
    _own = own;
    if (!isGame) _global = own;
    notifyListeners();
  }

  Future<void> reset() => set({for (final key in keys) key: null});
}
