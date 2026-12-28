import 'dart:convert';

import 'package:flutter/widgets.dart';

class Strings {
  Strings(this._table, this.locale);

  static const String assetPath = 'assets/l10n/strings.json';
  static const List<String> supportedLocales = [
    'en',
    'ru',
    'de',
    'es',
    'fr',
    'zh',
    'pt',
    'pt-BR',
  ];

  final Map<String, Map<String, String>> _table;
  final String locale;

  static Future<Map<String, Map<String, String>>> loadTable(
    AssetBundle bundle,
  ) async {
    final decoded =
        jsonDecode(await bundle.loadString(assetPath)) as Map<String, Object?>;
    return {
      for (final entry in decoded.entries)
        entry.key: (entry.value as Map<String, Object?>).map(
          (k, v) => MapEntry(k, v as String),
        ),
    };
  }

  static String resolve(String requested) {
    if (supportedLocales.contains(requested)) return requested;
    final base = requested.split(RegExp('[-_]')).first;
    return supportedLocales.contains(base) ? base : 'en';
  }

  Strings withLocale(String requested) => Strings(_table, resolve(requested));

  String text(String key, [String? fallback]) {
    final base = locale.split('-').first;
    return _table[locale]?[key] ??
        _table[base]?[key] ??
        _table['en']?[key] ??
        fallback ??
        key;
  }

  String format(
    String key,
    String fallback, {
    List<Object> args = const [],
    Map<String, Object> named = const {},
  }) {
    var next = 0;
    final filled = text(key, fallback).replaceAllMapped(
      RegExp(r'%(?:(\d+)\$)?(?:\.(\d+))?([sdf%])'),
      (m) {
        if (m[3] == '%') return '%';
        final index = m[1] != null ? int.parse(m[1]!) - 1 : next++;
        if (index >= args.length) return m[0]!;
        final value = args[index];
        return m[3] == 'f' && value is num
            ? value.toStringAsFixed(int.parse(m[2] ?? '6'))
            : '$value';
      },
    );
    return filled.replaceAllMapped(
      RegExp(r'\{(\w+)\}'),
      (m) => '${named[m[1]] ?? m[0]}',
    );
  }
}

class StringsScope extends InheritedWidget {
  const StringsScope({super.key, required this.strings, required super.child});

  final Strings strings;

  static Strings of(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<StringsScope>()!.strings;

  @override
  bool updateShouldNotify(StringsScope oldWidget) =>
      strings.locale != oldWidget.strings.locale;
}
