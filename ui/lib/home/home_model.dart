import 'dart:async';
import 'dart:ui' as ui;

import 'package:flutter/foundation.dart';

import '../core/edition.dart';
import '../core/platform_variant.dart';
import '../host/host_api.dart';
import '../theme/catalog.dart';

enum HomeLayout {
  list('home_layout_list', 'List'),
  ribbonHorizontal('home_layout_horizontal', 'Ribbon · horizontal'),
  ribbonVertical('home_layout_vertical', 'Ribbon · vertical'),
  libraryHorizontal('home_layout_library_horizontal', 'Library · horizontal'),
  libraryVertical('home_layout_library_vertical', 'Library · vertical'),
  tilesHorizontal('home_layout_tiles_horizontal', 'Tiles · horizontal'),
  tilesVertical('home_layout_tiles_vertical', 'Tiles · vertical'),
  cinematic('home_layout_cinematic', 'Cinematic');

  const HomeLayout(this.labelKey, this.fallbackLabel);

  final String labelKey;
  final String fallbackLabel;

  static const ported = values;

  static HomeLayout fromIndex(Object? index) {
    final layout = index is int && index >= 0 && index < values.length
        ? values[index]
        : list;
    return ported.contains(layout) ? layout : list;
  }
}

enum ImportOption {
  folder('import.folder', 'pkg.import.folder', 'Choose extracted game folder…'),
  pkg('import.pkg', 'pkg.import.choose', 'Choose PKG file…'),
  local('import.local', 'local_pkg_choose', 'Install a PKG already in LSX4…'),

  ps1('import.ps1', 'retro_import_ps1', 'Import PS1 game'),
  psp('import.psp', 'retro_import_psp', 'Import PSP game'),
  bios('import.bios', 'retro_import_bios', 'Import PS1 BIOS');

  const ImportOption(this.capability, this.labelKey, this.fallbackLabel);

  final String capability;
  final String labelKey;
  final String fallbackLabel;

  String get route => 'import:$name';
}

enum LibrarySort {
  manual('library_sort_manual', 'Manual order'),
  playableFirst('library_sort_supported_first', 'Playable first'),
  unplayableFirst('library_sort_unsupported_first', 'Unplayable first'),
  title('library_sort_name', 'Title A–Z');

  const LibrarySort(this.labelKey, this.fallbackLabel);

  final String labelKey;
  final String fallbackLabel;
}

enum HomeSection {
  device('home_device_title', 'Device'),
  compatibility('menu_compatibility_card', 'Tested compatible games'),
  themes('menu_themes_card', 'Themes'),
  cache('menu_render_cache', 'Render cache'),
  users('members_title', 'All users');

  const HomeSection(this.titleKey, this.fallbackTitle);

  final String titleKey;
  final String fallbackTitle;
}

sealed class HomeItem {
  const HomeItem();

  String get id;
}

class SectionItem extends HomeItem {
  const SectionItem(this.section);

  final HomeSection section;

  @override
  String get id => 'menu:${section.name}';
}

class GameItem extends HomeItem {
  const GameItem(this.game);

  final GameEntry game;

  @override
  String get id => game.id;
}

class SupportItem extends HomeItem {
  const SupportItem();

  static const url = 'https://ko-fi.com/lsx';

  @override
  String get id => 'support';
}

abstract final class Prefs {
  static const layout = 'ui.layout';
  static const theme = 'ui.theme';
  static const sort = 'ui.sort';
  static const reverse = 'ui.reverse';
  static const manualOrder = 'ui.manualOrder';
  static const language = 'ui.language';
  static const music = 'ui.music';
  static const effects = 'ui.effects';

  static const autoRotate = 'ui.autoRotate';

  static const showExecutionMode = 'ui.showExecutionMode';
  static const all = [
    layout,
    theme,
    sort,
    reverse,
    manualOrder,
    language,
    music,
    effects,
    autoRotate,
    showExecutionMode,
  ];
}

class HomeModel extends ChangeNotifier {
  HomeModel({
    required this.host,
    required this.platform,
    required this.edition,
  });

  final HostApi host;
  final PlatformVariant platform;
  final Edition edition;

  HostInfo info = const HostInfo(appVersion: '', locale: 'en');

  List<GameEntry> _games = const [];
  HomeLayout layout = HomeLayout.list;
  int _themeIndex = 0;
  LibrarySort sort = LibrarySort.manual;
  bool reversed = false;
  List<String> _manualOrder = const [];
  String search = '';
  String? selectedId;
  String language = 'en';
  bool music = true;
  bool effects = true;
  bool autoRotate = false;
  bool showExecutionMode = false;
  String? pendingStatus;

  String? workStatus;
  bool workBusy = false;
  Timer? _workResult;
  static const workResultTime = Duration(seconds: 8);
  bool loaded = false;
  bool loadFailed = false;
  bool _disposed = false;
  bool _refreshRequested = false;
  Future<void>? _refreshTask;
  StreamSubscription<HostEvent>? _events;

  Lsx4Theme get theme =>
      themeCatalogue[edition.availableTheme(
        _themeIndex,
        themeCatalogue.length,
      )];

  Future<void> start() async {
    if (_disposed) return;
    _events ??= host.events().listen(
      _onEvent,
      onError: (Object error, StackTrace stack) => _readFailed(),
    );
    try {
      final current = await host.info();
      if (_disposed) return;
      info = current;
      await refresh();
    } on Exception {
      _readFailed();
    }
  }

  void _readFailed() {
    if (_disposed) return;
    loadFailed = true;
    loaded = true;
    notifyListeners();
  }

  Future<void> refresh() {
    if (_disposed) return Future.value();
    _refreshRequested = true;
    return _refreshTask ??= _drainRefresh();
  }

  Future<void> _drainRefresh() async {
    try {
      do {
        _refreshRequested = false;
        try {
          await _readLibrary();
        } on Exception {
          _readFailed();
        }
      } while (_refreshRequested && !_disposed);
    } finally {
      _refreshTask = null;
    }
  }

  Future<void> _readLibrary() async {
    final prefs = await host.preferences(Prefs.all);
    if (_disposed) return;
    final games = await host.games();
    if (_disposed) return;
    layout = HomeLayout.fromIndex(prefs[Prefs.layout]);
    _themeIndex = prefs[Prefs.theme] as int? ?? 0;
    sort =
        LibrarySort.values.elementAtOrNull(prefs[Prefs.sort] as int? ?? 0) ??
        LibrarySort.manual;
    reversed = prefs[Prefs.reverse] as bool? ?? false;
    final order = prefs[Prefs.manualOrder] as String? ?? '';
    _manualOrder = order.isEmpty ? const [] : order.split(',');
    language = prefs[Prefs.language] as String? ?? info.locale;
    music = prefs[Prefs.music] as bool? ?? true;
    effects = prefs[Prefs.effects] as bool? ?? true;
    autoRotate = prefs[Prefs.autoRotate] as bool? ?? false;
    showExecutionMode = prefs[Prefs.showExecutionMode] as bool? ?? false;
    _games = games;
    loadFailed = false;
    loaded = true;
    notifyListeners();
  }

  void _onEvent(HostEvent event) {
    if (_disposed) return;
    switch (event) {
      case LibraryChanged():
        refresh();
      case LaunchProgress(:final status):
        pendingStatus = status;
        notifyListeners();
      case LaunchEnded():
        pendingStatus = null;
        refresh();
      case NativeOverlay(:final active):
        backgroundOnly = active;
        notifyListeners();
      case HostStatus(:final kind, :final message, :final busy):
        _onWorkStatus(kind, message, busy);
    }
  }

  void _onWorkStatus(String kind, String message, bool busy) {
    if (kind == 'scan') return;
    _workResult?.cancel();
    workStatus = message.isEmpty ? null : message;
    workBusy = busy && workStatus != null;
    if (!busy && workStatus != null) {
      _workResult = Timer(workResultTime, () {
        workStatus = null;
        notifyListeners();
      });
    }
    notifyListeners();
  }

  ui.Image? hostGlyph;

  bool backgroundOnly = false;

  List<GameEntry> get visibleGames {
    final query = search.trim().toLowerCase();
    final indices = {for (final (i, g) in _games.indexed) g.id: i};
    final result = [
      for (final game in _games)
        if (query.isEmpty ||
            game.title.toLowerCase().contains(query) ||
            game.id.toLowerCase().contains(query))
          game,
    ];
    switch (sort) {
      case LibrarySort.manual when _manualOrder.isNotEmpty:
        final ranks = {for (final (i, id) in _manualOrder.indexed) id: i};
        int rank(GameEntry g) =>
            ranks[g.id] ?? _manualOrder.length + indices[g.id]!;
        result.sort((a, b) => rank(a).compareTo(rank(b)));
      case LibrarySort.playableFirst || LibrarySort.unplayableFirst:
        final wanted = sort == LibrarySort.playableFirst
            ? ReportStatus.playable
            : ReportStatus.unplayable;
        int priority(GameEntry g) => _statusOf(g) == ReportStatus.unknown
            ? 2
            : (_statusOf(g) == wanted ? 0 : 1);
        result.sort((a, b) {
          final byStatus = priority(a).compareTo(priority(b));
          return byStatus != 0
              ? byStatus
              : indices[a.id]!.compareTo(indices[b.id]!);
        });
      case LibrarySort.title:
        result.sort(
          (a, b) => a.title.toLowerCase().compareTo(b.title.toLowerCase()),
        );
      case LibrarySort.manual:
        break;
    }
    return reversed ? result.reversed.toList() : result;
  }

  static ReportStatus _statusOf(GameEntry game) =>
      game.status != ReportStatus.unknown || game.observedFps == null
      ? game.status
      : ReportStatus.playable;

  List<HomeItem> get entries {
    final games = visibleGames;
    final searching = search.trim().isNotEmpty;
    return [
      if (!searching && edition.showsSupportItem(platform)) const SupportItem(),
      if (!searching)
        for (final section in HomeSection.values) SectionItem(section),
      for (final game in games)
        if (game.platform == ConsolePlatform.ps5) GameItem(game),
      for (final game in games)
        if (game.platform == ConsolePlatform.ps4) GameItem(game),
      for (final game in games)
        if (game.platform.retro) GameItem(game),
    ];
  }

  HomeItem? get selected {
    final items = entries;
    if (items.isEmpty) return null;
    return items.firstWhere(
      (item) => item.id == selectedId,
      orElse: () => items.first,
    );
  }

  void select(HomeItem item) {
    if (selectedId == item.id) return;
    selectedId = item.id;
    notifyListeners();
  }

  void setSearch(String value) {
    search = value;
    if (value.isEmpty) selectedId = null;
    notifyListeners();
  }

  void setLanguage(String value) {
    language = value;
    host.setPreference(Prefs.language, value);
    notifyListeners();
  }

  void setMusic(bool value) {
    music = value;
    host.setPreference(Prefs.music, value);
    notifyListeners();
  }

  void setEffects(bool value) {
    effects = value;
    host.setPreference(Prefs.effects, value);
    notifyListeners();
  }

  void setAutoRotate(bool value) {
    autoRotate = value;
    host.setPreference(Prefs.autoRotate, value);
    notifyListeners();
  }

  void setShowExecutionMode(bool value) {
    showExecutionMode = value;
    host.setPreference(Prefs.showExecutionMode, value);
    notifyListeners();
  }

  Future<bool> markGame(GameEntry game, {required bool playable}) async {
    await host.markGame(game.id, playable: playable);
    await refresh();

    return !info.can('markGame.nativeReport') && !game.platform.retro;
  }

  void setLayout(HomeLayout value) {
    layout = value;
    host.setPreference(Prefs.layout, value.index);
    notifyListeners();
  }

  void setTheme(int index) {
    _themeIndex = index;
    host.setPreference(Prefs.theme, index);
    notifyListeners();
  }

  void setSort(LibrarySort value) {
    sort = value;
    reversed = false;
    host.setPreference(Prefs.sort, value.index);
    host.setPreference(Prefs.reverse, false);
    notifyListeners();
  }

  void setReversed(bool value) {
    reversed = value;
    host.setPreference(Prefs.reverse, value);
    notifyListeners();
  }

  void moveToTop(String gameId) {
    final ids = [for (final game in visibleGames) game.id]..remove(gameId);
    _manualOrder = [gameId, ...ids];
    sort = LibrarySort.manual;
    reversed = false;
    host.setPreference(Prefs.manualOrder, _manualOrder.join(','));
    host.setPreference(Prefs.sort, sort.index);
    host.setPreference(Prefs.reverse, false);
    notifyListeners();
  }

  List<ImportOption> get importOptions => [
    for (final option in ImportOption.values)
      if (info.can(option.capability)) option,
  ];

  GameEntry? gameById(String id) {
    for (final game in _games) {
      if (game.id == id) return game;
    }
    return null;
  }

  Future<void> setStatus(GameEntry game, ReportStatus status) async {
    await host.setGameStatus(game.id, status);
    await refresh();
  }

  Future<void> launch(GameEntry game) => host.launch(game.id);

  @override
  void dispose() {
    _disposed = true;
    _events?.cancel();
    _workResult?.cancel();
    super.dispose();
  }
}
