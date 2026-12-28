import 'dart:ui' as ui;

import 'package:flutter/material.dart';

import '../core/strings.dart';
import '../host/host_api.dart';
import '../routes.dart';
import '../theme/theme_scope.dart';
import 'backdrop/home_backdrop.dart';
import 'cinematic.dart';
import 'home_model.dart';
import 'widgets/game_cover.dart';
import 'widgets/glass_surface.dart';
import 'widgets/hold_to_mark.dart';

class HomeScreen extends StatefulWidget {
  const HomeScreen({super.key, required this.model, this.hostGlyph});

  final HomeModel model;
  final ui.Image? hostGlyph;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  bool _searching = false;
  bool _cinematicLibrary = false;
  final _searchField = TextEditingController();

  HomeModel get model => widget.model;

  @override
  void dispose() {
    _searchField.dispose();
    super.dispose();
  }

  void _toggleSearch() {
    setState(() => _searching = !_searching);
    if (!_searching) {
      _searchField.clear();
      model.setSearch('');
    }
  }

  void _activate(HomeItem item) {
    model.select(item);
    switch (item) {
      case GameItem(:final game) when !game.installed:
        openRoute(context, model, 'game:${game.id}');
      case GameItem(:final game):
        model.launch(game);
      case SectionItem(:final section):
        openRoute(context, model, section.name);
      case SupportItem():
        model.host.openUrl(SupportItem.url);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final theme = ThemeScope.of(context);
    return Scaffold(
      backgroundColor: theme.gradient[1],
      body: Stack(
        fit: StackFit.expand,
        children: [
          if (model.layout == HomeLayout.cinematic)
            CinematicBackdrop(host: model.host, game: _cinematicGame)
          else
            HomeBackdrop(
              theme: theme,
              glyph: model.platform.homeGlyph,
              hostGlyph: widget.hostGlyph,
            ),
          if (model.selected case GameItem(:final game)
              when model.layout != HomeLayout.list &&
                  model.layout != HomeLayout.cinematic)
            IgnorePointer(
              child: Opacity(
                opacity: 0.15,
                child: ImageFiltered(
                  imageFilter: ui.ImageFilter.blur(sigmaX: 12, sigmaY: 12),
                  child: GameCover(
                    key: ValueKey('hero-${game.id}'),
                    host: model.host,
                    game: game,
                    hero: true,
                  ),
                ),
              ),
            ),
          SafeArea(
            bottom: false,
            child: BackdropGroup(
              child: LayoutBuilder(
                builder: (context, constraints) => Padding(
                  padding: const EdgeInsets.fromLTRB(20, 12, 20, 0),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      _Header(
                        model: model,
                        compact: constraints.maxWidth < 540,
                        searching: _searching,
                        onSearch: _toggleSearch,
                      ),
                      if (model.loadFailed) ...[
                        const SizedBox(height: 8),
                        GlassSurface(
                          radius: 12,
                          child: Padding(
                            padding: const EdgeInsets.symmetric(
                              horizontal: 12,
                              vertical: 6,
                            ),
                            child: Row(
                              children: [
                                Expanded(
                                  child: Text(
                                    s.text(
                                      'library_refresh_failed',
                                      "Couldn't refresh the game list.",
                                    ),
                                  ),
                                ),
                                const SizedBox(width: 8),
                                TextButton(
                                  onPressed: model.start,
                                  child: Text(
                                    s.text('thanks_retry', 'Try again'),
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ),
                      ],
                      if (_searching) ...[
                        SizedBox(height: constraints.maxHeight < 430 ? 8 : 14),
                        _SearchBar(
                          controller: _searchField,
                          onChanged: model.setSearch,
                          hint: s.text('Поиск игры', 'Search games'),
                        ),
                      ],
                      if (model.pendingStatus case final status?) ...[
                        const SizedBox(height: 8),
                        _StatusBanner(text: status, busy: true),
                      ] else if (model.workStatus case final status?) ...[
                        const SizedBox(height: 8),
                        _StatusBanner(
                          key: const ValueKey('work-status'),
                          text: status,
                          busy: model.workBusy,
                        ),
                      ],
                      SizedBox(height: constraints.maxHeight < 430 ? 8 : 14),
                      Expanded(child: _content(context)),
                    ],
                  ),
                ),
              ),
            ),
          ),

          if (model.backgroundOnly)
            Positioned.fill(
              child: AbsorbPointer(
                child: model.layout == HomeLayout.cinematic
                    ? CinematicBackdrop(host: model.host, game: _cinematicGame)
                    : HomeBackdrop(
                        theme: theme,
                        glyph: model.platform.homeGlyph,
                        hostGlyph: widget.hostGlyph,
                      ),
              ),
            ),
        ],
      ),
    );
  }

  GameEntry? get _cinematicGame => switch (model.selected) {
    GameItem(:final game) => game,
    _ => [
      for (final item in model.entries)
        if (item is GameItem) item.game,
    ].firstOrNull,
  };

  Widget _content(BuildContext context) {
    final entries = model.entries;
    if (model.loaded && entries.isEmpty) {
      final s = StringsScope.of(context);
      return Center(
        child: Text(
          s.text('library_search_empty', 'No results'),
          style: const TextStyle(fontSize: 15),
        ),
      );
    }
    return switch (model.layout) {
      HomeLayout.ribbonHorizontal => _Ribbon(
        model: model,
        entries: entries,
        onActivate: _activate,
        horizontal: true,
      ),
      HomeLayout.ribbonVertical => _Ribbon(
        model: model,
        entries: entries,
        onActivate: _activate,
        horizontal: false,
      ),
      HomeLayout.tilesHorizontal => _Tiles(
        model: model,
        entries: entries,
        onActivate: _activate,
        horizontal: true,
      ),
      HomeLayout.tilesVertical => _Tiles(
        model: model,
        entries: entries,
        onActivate: _activate,
        horizontal: false,
      ),
      HomeLayout.libraryHorizontal => _LibraryHorizontal(
        model: model,
        entries: entries,
        onActivate: _activate,
      ),
      HomeLayout.libraryVertical => _LibraryVertical(
        model: model,
        entries: entries,
        onActivate: _activate,
      ),
      HomeLayout.cinematic => CinematicHome(
        model: model,
        showingLibrary: _cinematicLibrary,
        onActivate: _activate,
        onShowLibrary: (library) => setState(() => _cinematicLibrary = library),
      ),
      _ => _ListLayout(model: model, entries: entries, onActivate: _activate),
    };
  }
}

class _Header extends StatelessWidget {
  const _Header({
    required this.model,
    required this.compact,
    required this.searching,
    required this.onSearch,
  });

  final HomeModel model;
  final bool compact;
  final bool searching;
  final VoidCallback onSearch;

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final theme = ThemeScope.of(context);
    Widget button(IconData icon, String label, VoidCallback onTap) =>
        IconButton(
          icon: Icon(icon),
          tooltip: label,
          onPressed: onTap,
          color: theme.foreground,
          constraints: const BoxConstraints.tightFor(width: 42, height: 42),
        );
    final layoutMenu = PopupMenuButton<HomeLayout>(
      tooltip: s.text('home_layout_action', 'Library view'),
      icon: Icon(Icons.view_carousel_outlined, color: theme.foreground),
      onSelected: model.setLayout,
      itemBuilder: (_) => [
        for (final layout in HomeLayout.ported)
          CheckedPopupMenuItem(
            value: layout,
            checked: layout == model.layout,
            child: Text(s.text(layout.labelKey, layout.fallbackLabel)),
          ),
      ],
    );
    final sortMenu = PopupMenuButton<Object>(
      tooltip: s.text('library_sort', 'Sort games'),
      icon: Icon(Icons.swap_vert, color: theme.foreground),
      onSelected: (value) => value is LibrarySort
          ? model.setSort(value)
          : model.setReversed(!model.reversed),
      itemBuilder: (_) => [
        for (final sort in LibrarySort.values)
          CheckedPopupMenuItem<Object>(
            value: sort,
            checked: sort == model.sort,
            child: Text(s.text(sort.labelKey, sort.fallbackLabel)),
          ),
        const PopupMenuDivider(),
        CheckedPopupMenuItem<Object>(
          value: 'reverse',
          checked: model.reversed,
          child: Text(s.text('library_sort_reverse', 'Reverse order')),
        ),
      ],
    );
    return GlassSurface(
      radius: 16,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 12),
        child: Row(
          children: [
            Expanded(
              child: Align(
                alignment: Alignment.centerLeft,
                child: FittedBox(
                  fit: BoxFit.scaleDown,
                  child: Text(
                    'LSX4',
                    style: TextStyle(
                      fontSize: compact ? 22 : 25,
                      fontWeight: FontWeight.w300,
                      letterSpacing: compact ? 1 : 3,
                      color: theme.foreground,
                    ),
                  ),
                ),
              ),
            ),
            button(
              searching ? Icons.close : Icons.search,
              searching
                  ? s.text('close', 'Close search')
                  : s.text('Поиск игры', 'Search games'),
              onSearch,
            ),
            if (!compact) ...[
              layoutMenu,
              sortMenu,
              _ImportButton(model: model),
            ] else
              PopupMenuButton<String>(
                tooltip: s.text('home_library_controls', 'Library controls'),
                icon: Icon(Icons.more_horiz, color: theme.foreground),
                onSelected: model.host.openNative,
                itemBuilder: (context) => [
                  PopupMenuItem(
                    enabled: false,
                    child: Row(children: [layoutMenu, sortMenu]),
                  ),
                  for (final option in model.importOptions)
                    PopupMenuItem(
                      value: option.route,
                      child: Text(
                        s.text(option.labelKey, option.fallbackLabel),
                      ),
                    ),
                ],
              ),
            button(
              Icons.settings_outlined,
              s.text('Настройки', 'Settings'),
              () => openRoute(context, model, 'settings'),
            ),
          ],
        ),
      ),
    );
  }
}

class _StatusBanner extends StatelessWidget {
  const _StatusBanner({super.key, required this.text, required this.busy});

  final String text;
  final bool busy;

  @override
  Widget build(BuildContext context) {
    return GlassSurface(
      radius: 12,
      child: Padding(
        padding: const EdgeInsets.all(10),
        child: Row(
          children: [
            SizedBox.square(
              dimension: 18,
              child: busy
                  ? const CircularProgressIndicator(strokeWidth: 2)
                  : Icon(
                      Icons.info_outline,
                      size: 18,
                      color: ThemeScope.of(context).foreground,
                    ),
            ),
            const SizedBox(width: 10),
            Expanded(child: Text(text, style: const TextStyle(fontSize: 12))),
          ],
        ),
      ),
    );
  }
}

class _ImportButton extends StatelessWidget {
  const _ImportButton({required this.model});

  final HomeModel model;

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final theme = ThemeScope.of(context);
    return PopupMenuButton<ImportOption>(
      tooltip: s.text('pkg.import.title', 'Import game'),
      icon: Icon(Icons.add, color: theme.foreground),
      onSelected: (option) => model.host.openNative(option.route),
      itemBuilder: (_) => [
        for (final option in model.importOptions)
          PopupMenuItem(
            value: option,
            child: Text(s.text(option.labelKey, option.fallbackLabel)),
          ),
      ],
    );
  }
}

class _SearchBar extends StatelessWidget {
  const _SearchBar({
    required this.controller,
    required this.onChanged,
    required this.hint,
  });

  final TextEditingController controller;
  final ValueChanged<String> onChanged;
  final String hint;

  @override
  Widget build(BuildContext context) {
    final theme = ThemeScope.of(context);
    return GlassSurface(
      radius: 12,
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 12),
        child: Row(
          children: [
            Icon(Icons.search, color: theme.accent),
            const SizedBox(width: 8),
            Expanded(
              child: TextField(
                controller: controller,
                autofocus: true,
                autocorrect: false,
                onChanged: onChanged,
                textInputAction: TextInputAction.search,
                style: TextStyle(color: theme.foreground),
                decoration: InputDecoration(
                  hintText: hint,
                  border: InputBorder.none,
                  isDense: true,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _SectionArt extends StatelessWidget {
  const _SectionArt(this.section);

  final HomeSection section;

  static const _icons = {
    HomeSection.device: Icons.phone_iphone,
    HomeSection.compatibility: Icons.verified_outlined,
    HomeSection.themes: Icons.palette_outlined,
    HomeSection.cache: Icons.memory,
    HomeSection.users: Icons.people_outline,
  };

  @override
  Widget build(BuildContext context) {
    final theme = ThemeScope.of(context);
    return DecoratedBox(
      decoration: BoxDecoration(
        gradient: LinearGradient(
          colors: [theme.accent.withValues(alpha: 0.35), theme.gradient[2]],
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
        ),
      ),
      child: Center(
        child: Icon(_icons[section], color: theme.foreground, size: 26),
      ),
    );
  }
}

class _SupportArt extends StatelessWidget {
  const _SupportArt();

  @override
  Widget build(BuildContext context) {
    final theme = ThemeScope.of(context);
    return DecoratedBox(
      decoration: BoxDecoration(
        gradient: LinearGradient(
          colors: [theme.accent.withValues(alpha: 0.35), theme.gradient[2]],
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
        ),
      ),
      child: const Center(
        child: Icon(Icons.favorite, color: Color(0xffffb7d5), size: 26),
      ),
    );
  }
}

Widget _artwork(
  HomeModel model,
  HomeItem item, {
  bool hero = false,
  BoxFit fit = BoxFit.cover,
  bool badge = true,
}) => switch (item) {
  GameItem(:final game) when !badge => GameCover(
    host: model.host,
    game: game,
    hero: hero,
    fit: fit,
  ),
  GameItem(:final game) => Stack(
    fit: StackFit.expand,
    children: [
      GameCover(host: model.host, game: game, hero: hero, fit: fit),
      Positioned(
        left: 8,
        top: 8,
        child: PlatformBadge(platform: game.platform),
      ),
    ],
  ),
  SectionItem(:final section) => _SectionArt(section),
  SupportItem() => const _SupportArt(),
};

String _title(BuildContext context, HomeItem item) {
  final s = StringsScope.of(context);
  return switch (item) {
    GameItem(:final game) => game.title,
    SectionItem(:final section) => s.text(
      section.titleKey,
      section.fallbackTitle,
    ),
    SupportItem() => s.text('gold_promo_row', 'Support the developer'),
  };
}

class _HomeRow extends StatelessWidget {
  const _HomeRow({required this.model, required this.item});

  final HomeModel model;
  final HomeItem item;

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final theme = ThemeScope.of(context);
    final secondary = theme.foreground.withValues(alpha: 0.65);
    return Row(
      children: [
        ClipRRect(
          borderRadius: BorderRadius.circular(9),

          child: SizedBox.square(
            dimension: item is GameItem ? 52 : 44,
            child: _artwork(model, item, badge: false),
          ),
        ),
        const SizedBox(width: 14),
        Expanded(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                _title(context, item),
                maxLines: 2,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  fontSize: item is GameItem ? 17 : 16,
                  fontWeight: FontWeight.w500,
                  color: theme.foreground,
                ),
              ),
              if (item case GameItem(:final game)) ...[
                const SizedBox(height: 5),
                Row(
                  children: [
                    PlatformBadge(platform: game.platform),
                    const SizedBox(width: 8),
                    Flexible(
                      child: Text(
                        game.id,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(fontSize: 11, color: secondary),
                      ),
                    ),
                    if (game.observedFps case final fps?) ...[
                      const SizedBox(width: 8),
                      Flexible(
                        child: Text(
                          'JIT · ${fps.toStringAsFixed(1)} FPS',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontSize: 11,
                            color: Colors.green,
                          ),
                        ),
                      ),
                    ],
                  ],
                ),

                if (!game.installed || game.sizeBytes > 0) ...[
                  const SizedBox(height: 5),
                  Text(
                    game.installed
                        ? _bytes(game.sizeBytes)
                        : s.text(
                            'jit.setup.files.missing',
                            'Files not imported',
                          ),
                    style: TextStyle(fontSize: 11, color: secondary),
                  ),
                ],
              ],
            ],
          ),
        ),
        if (item is! GameItem) Icon(Icons.chevron_right, color: theme.accent),
      ],
    );
  }

  static String _bytes(int bytes) {
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    var value = bytes.toDouble();
    var unit = 0;
    while (value >= 1000 && unit < units.length - 1) {
      value /= 1000;
      unit++;
    }
    return '${value.toStringAsFixed(value < 10 && unit > 0 ? 1 : 0)} ${units[unit]}';
  }
}

class _ItemButton extends StatelessWidget {
  const _ItemButton({
    required this.model,
    required this.item,
    required this.onActivate,
    required this.child,
  });

  final HomeModel model;
  final HomeItem item;
  final ValueChanged<HomeItem> onActivate;
  final Widget child;

  @override
  Widget build(BuildContext context) => Semantics(
    button: true,
    label: _title(context, item),
    value: switch (item) {
      GameItem(:final game) => game.platform.label,
      _ => null,
    },
    child: switch (item) {
      GameItem(:final game) => HoldToMark(
        onTap: () => onActivate(item),
        onDetails: () => openRoute(context, model, 'game:${game.id}'),
        onMark: (playable) async {
          if (await model.markGame(game, playable: playable) &&
              context.mounted) {
            await openRoute(context, model, 'report:${game.id}');
          }
        },
        child: child,
      ),
      _ => GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: () => onActivate(item),
        child: child,
      ),
    },
  );
}

class _ListLayout extends StatelessWidget {
  const _ListLayout({
    required this.model,
    required this.entries,
    required this.onActivate,
  });

  final HomeModel model;
  final List<HomeItem> entries;
  final ValueChanged<HomeItem> onActivate;

  @override
  Widget build(BuildContext context) => RefreshIndicator(
    onRefresh: model.refresh,
    child: ListView.separated(
      padding: const EdgeInsets.only(bottom: 4),
      itemCount: entries.length,
      separatorBuilder: (_, _) => const SizedBox(height: 8),
      itemBuilder: (context, index) {
        final item = entries[index];
        return _ItemButton(
          model: model,
          item: item,
          onActivate: onActivate,
          child: GlassSurface(
            radius: 16,
            child: Padding(
              padding: const EdgeInsets.all(8),
              child: _HomeRow(model: model, item: item),
            ),
          ),
        );
      },
    ),
  );
}

class _SelectedHeading extends StatelessWidget {
  const _SelectedHeading({required this.item});

  final HomeItem item;

  @override
  Widget build(BuildContext context) {
    final theme = ThemeScope.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(
          _title(context, item),
          maxLines: 2,
          overflow: TextOverflow.ellipsis,
          style: TextStyle(
            fontSize: 22,
            fontWeight: FontWeight.w300,
            color: theme.foreground,
          ),
        ),
        if (item case GameItem(:final game)) ...[
          const SizedBox(height: 4),
          Row(
            children: [
              PlatformBadge(platform: game.platform),
              const SizedBox(width: 8),
              Flexible(
                child: Text(
                  game.id +
                      (game.observedFps == null
                          ? ''
                          : ' · JIT ${game.observedFps!.toStringAsFixed(1)} FPS'),
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(fontSize: 12, color: theme.accent),
                ),
              ),
            ],
          ),
        ],
      ],
    );
  }
}

class _Ribbon extends StatelessWidget {
  const _Ribbon({
    required this.model,
    required this.entries,
    required this.onActivate,
    required this.horizontal,
  });

  final HomeModel model;
  final List<HomeItem> entries;
  final ValueChanged<HomeItem> onActivate;
  final bool horizontal;

  @override
  Widget build(BuildContext context) {
    final selected = model.selected;
    return LayoutBuilder(
      builder: (context, size) {
        final phoneLandscape = MediaQuery.sizeOf(context).height < 500;
        final roomy = MediaQuery.sizeOf(context).shortestSide >= 600;
        final wideRows = !horizontal || !roomy && !phoneLandscape;
        final cardHeight = phoneLandscape
            ? (size.maxHeight * 0.28).clamp(96.0, 150.0)
            : (size.maxHeight * 0.42).clamp(96.0, 280.0);
        return Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (selected != null) _SelectedHeading(item: selected),
            const SizedBox(height: 12),
            Expanded(
              child: wideRows
                  ? ListView.separated(
                      itemCount: entries.length,
                      separatorBuilder: (_, _) => const SizedBox(height: 10),
                      itemBuilder: (context, i) => _ItemButton(
                        model: model,
                        item: entries[i],
                        onActivate: onActivate,
                        child: GlassSurface(
                          radius: 14,
                          selected: entries[i].id == selected?.id,
                          child: Padding(
                            padding: const EdgeInsets.all(8),
                            child: _HomeRow(model: model, item: entries[i]),
                          ),
                        ),
                      ),
                    )
                  : ListView.separated(
                      scrollDirection: Axis.horizontal,
                      padding: const EdgeInsets.all(6),
                      itemCount: entries.length,
                      separatorBuilder: (_, _) => const SizedBox(width: 18),
                      itemBuilder: (context, i) {
                        final item = entries[i];
                        final isSelected = item.id == selected?.id;
                        final width = phoneLandscape
                            ? (isSelected ? 220.0 : 180.0)
                            : cardHeight * (isSelected ? 1.45 : 1.2);
                        return Center(
                          child: _ItemButton(
                            model: model,
                            item: item,
                            onActivate: (item) => isSelected
                                ? onActivate(item)
                                : model.select(item),
                            child: AnimatedContainer(
                              duration: const Duration(milliseconds: 180),
                              curve: Curves.easeOut,
                              width: width,
                              height: cardHeight,
                              child: GlassSurface(
                                radius: 15,
                                selected: isSelected,
                                child: Padding(
                                  padding: const EdgeInsets.all(5),
                                  child: ClipRRect(
                                    borderRadius: BorderRadius.circular(10),
                                    child: _artwork(model, item, hero: true),
                                  ),
                                ),
                              ),
                            ),
                          ),
                        );
                      },
                    ),
            ),
          ],
        );
      },
    );
  }
}

class _LibraryHorizontal extends StatelessWidget {
  const _LibraryHorizontal({
    required this.model,
    required this.entries,
    required this.onActivate,
  });

  final HomeModel model;
  final List<HomeItem> entries;
  final ValueChanged<HomeItem> onActivate;

  @override
  Widget build(BuildContext context) {
    final theme = ThemeScope.of(context);
    final selected = model.selected;
    return LayoutBuilder(
      builder: (context, size) {
        final phoneLandscape = MediaQuery.sizeOf(context).height < 500;
        final width = phoneLandscape
            ? 148.0
            : (size.maxHeight * 0.36).clamp(148.0, 260.0);
        final height = phoneLandscape
            ? (size.maxHeight * 0.40).clamp(130.0, 210.0)
            : (size.maxHeight * 0.70).clamp(130.0, 340.0);
        return Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SizedBox(
              width: 58,
              child: Padding(
                padding: const EdgeInsets.only(top: 14),
                child: Column(
                  children: [
                    Icon(
                      Icons.auto_stories_outlined,
                      size: 34,
                      color: theme.accent,
                    ),
                    const SizedBox(height: 16),
                    Text(
                      'LSX4',
                      style: TextStyle(
                        fontSize: 12,
                        letterSpacing: 2,
                        color: theme.accent,
                      ),
                    ),
                  ],
                ),
              ),
            ),
            const SizedBox(width: 14),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  if (selected != null) _SelectedHeading(item: selected),
                  const SizedBox(height: 14),
                  SizedBox(
                    height: height + 8,
                    child: ListView.separated(
                      scrollDirection: Axis.horizontal,
                      padding: const EdgeInsets.all(4),
                      itemCount: entries.length,
                      separatorBuilder: (_, _) => const SizedBox(width: 12),
                      itemBuilder: (_, i) => SizedBox(
                        width: width,
                        child: _Tile(
                          model: model,
                          item: entries[i],
                          onActivate: onActivate,
                          selected: entries[i].id == selected?.id,
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
        );
      },
    );
  }
}

class _LibraryVertical extends StatelessWidget {
  const _LibraryVertical({
    required this.model,
    required this.entries,
    required this.onActivate,
  });

  final HomeModel model;
  final List<HomeItem> entries;
  final ValueChanged<HomeItem> onActivate;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, size) {
      final narrow = size.maxWidth < 600;
      final selected = model.selected;
      final artwork = selected == null
          ? const SizedBox.shrink()
          : _ItemButton(
              model: model,
              item: selected,
              onActivate: onActivate,
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Expanded(
                    child: ClipRRect(
                      borderRadius: BorderRadius.circular(14),
                      child: _artwork(
                        model,
                        selected,
                        hero: true,
                        fit: BoxFit.contain,
                      ),
                    ),
                  ),
                  const SizedBox(height: 12),
                  _SelectedHeading(item: selected),
                ],
              ),
            );
      final list = ListView.separated(
        itemCount: entries.length,
        separatorBuilder: (_, _) => const SizedBox(height: 8),
        itemBuilder: (_, i) => _ItemButton(
          model: model,
          item: entries[i],
          onActivate: onActivate,
          child: GlassSurface(
            radius: 14,
            selected: entries[i].id == selected?.id,
            child: Padding(
              padding: const EdgeInsets.all(8),
              child: _HomeRow(model: model, item: entries[i]),
            ),
          ),
        ),
      );
      return narrow
          ? Column(
              children: [
                SizedBox(
                  height: (size.maxHeight * 0.36).clamp(0.0, 190.0),
                  child: artwork,
                ),
                const SizedBox(height: 12),
                Expanded(child: list),
              ],
            )
          : Row(
              children: [
                Expanded(child: artwork),
                const SizedBox(width: 16),
                Expanded(child: list),
              ],
            );
    },
  );
}

class _Tiles extends StatelessWidget {
  const _Tiles({
    required this.model,
    required this.entries,
    required this.onActivate,
    required this.horizontal,
  });

  final HomeModel model;
  final List<HomeItem> entries;
  final ValueChanged<HomeItem> onActivate;
  final bool horizontal;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
    builder: (context, size) {
      final phoneLandscape = MediaQuery.sizeOf(context).height < 500;
      final rows = phoneLandscape
          ? 2
          : ((size.maxHeight + 12) / 180).floor().clamp(1, 4);
      final height = phoneLandscape
          ? ((size.maxHeight - 20) / 2).clamp(48.0, 154.0)
          : ((size.maxHeight - 8 - (rows - 1) * 12) / rows).clamp(
              96.0,
              double.infinity,
            );
      final columns = phoneLandscape
          ? 2
          : ((size.maxWidth + 12) / 222).floor().clamp(1, 12);
      Widget tile(int i) => _Tile(
        model: model,
        item: entries[i],
        onActivate: onActivate,
        selected: entries[i].id == model.selected?.id,
      );
      return horizontal
          ? GridView.builder(
              scrollDirection: Axis.horizontal,
              padding: const EdgeInsets.all(4),
              gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
                crossAxisCount: rows,
                mainAxisSpacing: 12,
                crossAxisSpacing: 12,
                childAspectRatio:
                    height /
                    (phoneLandscape ? 190 : (height * 1.4).clamp(180.0, 300.0)),
              ),
              itemCount: entries.length,
              itemBuilder: (_, i) => tile(i),
            )
          : GridView.builder(
              padding: const EdgeInsets.all(4),
              gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
                crossAxisCount: columns,
                mainAxisSpacing: 12,
                crossAxisSpacing: 12,
                mainAxisExtent: phoneLandscape
                    ? 128
                    : (size.maxWidth / columns * 0.76).clamp(140.0, 220.0),
              ),
              itemCount: entries.length,
              itemBuilder: (_, i) => tile(i),
            );
    },
  );
}

class _Tile extends StatelessWidget {
  const _Tile({
    required this.model,
    required this.item,
    required this.onActivate,
    required this.selected,
  });

  final HomeModel model;
  final HomeItem item;
  final ValueChanged<HomeItem> onActivate;
  final bool selected;

  @override
  Widget build(BuildContext context) {
    final theme = ThemeScope.of(context);
    return _ItemButton(
      model: model,
      item: item,
      onActivate: onActivate,
      child: GlassSurface(
        radius: 14,
        selected: selected,
        child: Stack(
          fit: StackFit.expand,
          children: [
            ClipRRect(
              borderRadius: BorderRadius.circular(14),
              child: _artwork(model, item, hero: true),
            ),
            Positioned(
              left: 5,
              right: 5,
              bottom: 5,
              child: GlassSurface(
                radius: 10,
                selected: selected,
                child: Padding(
                  padding: const EdgeInsets.all(8),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Text(
                        _title(context, item),
                        maxLines: 2,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          fontSize: 14,
                          fontWeight: FontWeight.w500,
                          color: theme.foreground,
                          shadows: const [
                            Shadow(blurRadius: 2, offset: Offset(0, 1)),
                          ],
                        ),
                      ),
                      if (item case GameItem(:final game))
                        Text(
                          game.id,
                          style: TextStyle(
                            fontSize: 9,
                            color: theme.foreground.withValues(alpha: 0.75),
                          ),
                        ),
                    ],
                  ),
                ),
              ),
            ),
            DecoratedBox(
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(14),
                border: Border.all(
                  color: selected
                      ? theme.accent.withValues(alpha: 0.8)
                      : Colors.white.withValues(alpha: 0.18),
                  width: selected ? 1.6 : 0.7,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
