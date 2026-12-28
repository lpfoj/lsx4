import 'dart:convert';

import 'package:flutter/services.dart';

import '../core/platform_variant.dart';

abstract final class CatalogAssets {
  static const managed = 'assets/catalog/managed_optimizations.json';
  static const patches = 'assets/catalog/patches.json';
  static const titlePresets = 'assets/catalog/title_presets.json';
}

class TitlePresets {
  const TitlePresets(this._settings);

  factory TitlePresets.fromJson(Map<String, Object?> json) => TitlePresets({
    for (final title
        in (json['titles'] as List<Object?>).cast<Map<String, Object?>>())
      (title['id'] as String).toUpperCase(): {
        for (final MapEntry(:key, :value)
            in (title['settings'] as Map<String, Object?>).entries)
          key: Map<String, Object?>.from(value as Map),
      },
  });

  static Future<TitlePresets> load(AssetBundle bundle) async =>
      TitlePresets.fromJson(
        jsonDecode(await bundle.loadString(CatalogAssets.titlePresets))
            as Map<String, Object?>,
      );

  final Map<String, Map<String, Map<String, Object?>>> _settings;

  Map<String, Object?> forTitle(String titleId, PlatformVariant platform) =>
      _settings[titleId.toUpperCase()]?[platformName(platform)] ?? const {};
}

String platformName(PlatformVariant platform) =>
    platform == PlatformVariant.ios ? 'ios' : 'android';

List<String> _strings(Object? raw, List<String> fallback) =>
    raw == null ? fallback : [...(raw as List<Object?>).cast<String>()];

class ManagedOption {
  const ManagedOption({
    required this.key,
    required this.labelKey,
    required this.label,
    required this.hintKey,
    required this.category,
    required this.defaultEnabled,
    this.nativeOption,
    this.platforms = const ['android', 'ios'],
    this.listedOn = const ['android', 'ios'],
    this.requires,
  });

  factory ManagedOption.fromJson(Map<String, Object?> json) => ManagedOption(
    key: json['key'] as String,
    labelKey: json['labelKey'] as String? ?? '',
    label: json['label'] as String? ?? json['key'] as String,
    hintKey: json['hintKey'] as String? ?? '',
    category: json['category'] as String? ?? 'platform',
    defaultEnabled: json['defaultEnabled'] as bool? ?? false,
    nativeOption: (json['nativeOption'] as num?)?.toInt(),
    platforms: _strings(json['platforms'], const ['android', 'ios']),
    listedOn: _strings(json['listedOn'], const ['android', 'ios']),
    requires: json['requires'] as String?,
  );

  final String key;
  final String labelKey;
  final String label;
  final String hintKey;
  final String category;
  final bool defaultEnabled;

  final int? nativeOption;

  final List<String> platforms;

  final List<String> listedOn;

  final String? requires;

  bool availableOn(PlatformVariant platform) =>
      platforms.contains(platformName(platform));

  bool listedOnPlatform(PlatformVariant platform) =>
      listedOn.contains(platformName(platform));
}

class ManagedChoiceValue {
  const ManagedChoiceValue(this.value, this.labelKey, this.label);

  final int value;
  final String labelKey;
  final String label;
}

class ManagedChoice {
  const ManagedChoice({
    required this.key,
    required this.labelKey,
    required this.label,
    required this.hintKey,
    required this.category,
    required this.defaultValue,
    required this.values,
    this.legacyKey,
    this.legacyWhenTrue,
  });

  factory ManagedChoice.fromJson(Map<String, Object?> json) {
    final legacy = json['legacy'] as Map<String, Object?>?;
    return ManagedChoice(
      key: json['key'] as String,
      labelKey: json['labelKey'] as String? ?? '',
      label: json['label'] as String? ?? '',
      hintKey: json['hintKey'] as String? ?? '',
      category: json['category'] as String? ?? 'graphics',
      defaultValue: (json['default'] as num?)?.toInt() ?? 0,
      values: [
        for (final raw
            in (json['values'] as List<Object?>? ?? const [])
                .cast<Map<String, Object?>>())
          ManagedChoiceValue(
            (raw['value'] as num).toInt(),
            raw['labelKey'] as String? ?? '',
            raw['label'] as String? ?? '',
          ),
      ],
      legacyKey: legacy?['key'] as String?,
      legacyWhenTrue: (legacy?['whenTrue'] as num?)?.toInt(),
    );
  }

  final String key;
  final String labelKey;
  final String label;
  final String hintKey;
  final String category;
  final int defaultValue;
  final List<ManagedChoiceValue> values;

  final String? legacyKey;
  final int? legacyWhenTrue;
}

class ManagedCatalogue {
  const ManagedCatalogue({required this.options, required this.choices});

  factory ManagedCatalogue.fromJson(Map<String, Object?> json) =>
      ManagedCatalogue(
        options: [
          for (final raw
              in (json['options'] as List<Object?>)
                  .cast<Map<String, Object?>>())
            ManagedOption.fromJson(raw),
        ],
        choices: [
          for (final raw
              in (json['choices'] as List<Object?>? ?? const [])
                  .cast<Map<String, Object?>>())
            ManagedChoice.fromJson(raw),
        ],
      );

  static Future<ManagedCatalogue> load(AssetBundle bundle) async =>
      ManagedCatalogue.fromJson(
        jsonDecode(await bundle.loadString(CatalogAssets.managed))
            as Map<String, Object?>,
      );

  static const categories = ['graphics', 'cpu', 'audio', 'platform'];

  final List<ManagedOption> options;
  final List<ManagedChoice> choices;

  List<String> get keys => [
    for (final option in options) option.key,
    for (final choice in choices) ...[choice.key, ?choice.legacyKey],
  ];
}

class GamePatch {
  const GamePatch({
    required this.id,
    required this.label,
    this.titleKey,
    this.defaultEnabled = false,
    this.group = '',
    this.conflicts = const [],
    this.note = '',
    this.author = '',
    this.version = '',
    this.category = 'Other',
    this.platforms = const ['ios'],
  });

  factory GamePatch.fromJson(Map<String, Object?> json) => GamePatch(
    id: json['id'] as String,
    label: json['label'] as String? ?? json['id'] as String,
    titleKey: json['titleKey'] as String?,
    defaultEnabled: json['defaultEnabled'] as bool? ?? false,
    group: json['group'] as String? ?? '',
    conflicts: _strings(json['conflicts'], const []),
    note: json['note'] as String? ?? '',
    author: json['author'] as String? ?? '',
    version: json['version'] as String? ?? '',
    category: json['category'] as String? ?? 'Other',
    platforms: _strings(json['platforms'], const ['ios']),
  );

  final String id;
  final String label;

  final String? titleKey;
  final bool defaultEnabled;
  final String group;
  final List<String> conflicts;
  final String note;
  final String author;
  final String version;
  final String category;
  final List<String> platforms;

  bool conflictsWith(GamePatch peer) =>
      (group.isNotEmpty && group == peer.group) ||
      conflicts.contains(peer.id) ||
      peer.conflicts.contains(id);
}

class PatchGame {
  const PatchGame({
    required this.id,
    required this.name,
    required this.titleIds,
    required this.patches,
    this.community = const [],
  });

  factory PatchGame.fromJson(Map<String, Object?> json) => PatchGame(
    id: json['id'] as String,
    name: json['name'] as String,
    titleIds: _strings(json['titleIds'], const []),
    patches: [
      for (final raw
          in (json['patches'] as List<Object?>).cast<Map<String, Object?>>())
        GamePatch.fromJson(raw),
    ],
    community: [
      for (final raw
          in (json['community'] as List<Object?>? ?? const [])
              .cast<Map<String, Object?>>())
        GamePatch.fromJson(raw),
    ],
  );

  final String id;
  final String name;
  final List<String> titleIds;
  final List<GamePatch> patches;
  final List<GamePatch> community;

  List<GamePatch> list(String source, PlatformVariant platform) => [
    for (final patch in source == 'community' ? community : patches)
      if (patch.platforms.contains(platformName(platform))) patch,
  ];
}

class PatchCatalogue {
  const PatchCatalogue(this.games);

  factory PatchCatalogue.fromJson(Map<String, Object?> json) => PatchCatalogue([
    for (final raw
        in (json['games'] as List<Object?>).cast<Map<String, Object?>>())
      PatchGame.fromJson(raw),
  ]);

  static Future<PatchCatalogue> load(AssetBundle bundle) async =>
      PatchCatalogue.fromJson(
        jsonDecode(await bundle.loadString(CatalogAssets.patches))
            as Map<String, Object?>,
      );

  final List<PatchGame> games;

  List<PatchGame> on(PlatformVariant platform) => [
    for (final game in games)
      if (game.list('android', platform).isNotEmpty ||
          game.list('community', platform).isNotEmpty)
        game,
  ];

  PatchGame? forTitle(String titleId) {
    for (final game in games) {
      if (game.titleIds.any((id) => id.toUpperCase() == titleId.toUpperCase())) {
        return game;
      }
    }
    return null;
  }
}

Map<String, bool> patchChange(
  List<GamePatch> patches,
  GamePatch changed,
  bool value,
) => {
  for (final peer in patches)
    if (value && peer.id != changed.id && changed.conflictsWith(peer))
      peer.id: false,
  changed.id: value,
};

Map<String, bool> managedChange(
  List<ManagedOption> options,
  ManagedOption changed,
  bool value,
) => {
  if (value && changed.requires != null) changed.requires!: true,
  if (!value)
    for (final peer in options)
      if (peer.requires == changed.key) peer.key: false,
  changed.key: value,
};
