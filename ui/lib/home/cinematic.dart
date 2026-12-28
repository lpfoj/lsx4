import 'package:flutter/material.dart';

import '../core/strings.dart';
import '../host/host_api.dart';
import '../routes.dart';
import '../theme/theme_scope.dart';
import 'home_model.dart';
import 'widgets/game_cover.dart';
import 'widgets/hold_to_mark.dart';

class CinematicBackdrop extends StatelessWidget {
  const CinematicBackdrop({super.key, required this.host, required this.game});

  final HostApi host;
  final GameEntry? game;

  @override
  Widget build(BuildContext context) {
    final theme = ThemeScope.of(context);
    final game = this.game;
    return IgnorePointer(
      child: Stack(
        fit: StackFit.expand,
        children: [
          DecoratedBox(
            decoration: BoxDecoration(
              gradient: LinearGradient(
                colors: [theme.gradient[1], Colors.black],
                begin: Alignment.topRight,
                end: Alignment.bottomLeft,
              ),
            ),
          ),
          if (game != null)
            AnimatedSwitcher(
              duration: MediaQuery.disableAnimationsOf(context)
                  ? Duration.zero
                  : const Duration(milliseconds: 280),
              child: GameCover(
                key: ValueKey(game.id),
                host: host,
                game: game,
                hero: true,
              ),
            ),
          const DecoratedBox(
            decoration: BoxDecoration(
              gradient: LinearGradient(
                colors: [
                  Color(0xc2000000),
                  Color(0x6e000000),
                  Color(0x42000000),
                ],
                stops: [0, 0.42, 1],
              ),
            ),
          ),
          const DecoratedBox(
            decoration: BoxDecoration(
              gradient: LinearGradient(
                begin: Alignment.topCenter,
                end: Alignment.bottomCenter,
                colors: [
                  Color(0x21000000),
                  Color(0x00000000),
                  Color(0xde000000),
                ],
                stops: [0, 0.46, 1],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class CinematicHome extends StatelessWidget {
  const CinematicHome({
    super.key,
    required this.model,
    required this.showingLibrary,
    required this.onShowLibrary,
    required this.onActivate,
  });

  final HomeModel model;
  final bool showingLibrary;
  final ValueChanged<bool> onShowLibrary;
  final ValueChanged<HomeItem> onActivate;

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    return LayoutBuilder(
      builder: (context, size) {
        final wide = size.maxWidth > size.maxHeight * 1.22;
        final games = [
          for (final item in model.entries)
            if (item is GameItem) item,
        ];
        final sections = [
          for (final item in model.entries)
            if (item is SectionItem) item,
        ];
        return Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                _Tab(
                  label: s.text('cinematic_games', 'Games'),
                  selected: !showingLibrary,
                  onTap: () => onShowLibrary(false),
                ),
                const SizedBox(width: 18),
                _Tab(
                  label: s.text('cinematic_library', 'Library'),
                  selected: showingLibrary,
                  onTap: () => onShowLibrary(true),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Expanded(
              child: games.isEmpty
                  ? Center(child: Text(s.text('cinematic_empty', 'No games')))
                  : showingLibrary
                  ? _library(context, size.biggest, wide, games, sections)
                  : _home(context, size.biggest, wide, games),
            ),
          ],
        );
      },
    );
  }

  GameItem _selected(List<GameItem> games) {
    final selected = model.selected;
    return selected is GameItem ? selected : games.first;
  }

  double _selectedSide(Size size, bool wide) =>
      (size.width * (wide ? 0.24 : 0.39))
          .clamp(0.0, size.height * (wide ? 0.46 : 0.26))
          .clamp(68.0, wide ? 166.0 : 148.0);

  double _gap(Size size) => (size.width * 0.024).clamp(8.0, 17.0);

  Widget _home(
    BuildContext context,
    Size size,
    bool wide,
    List<GameItem> games,
  ) {
    final s = StringsScope.of(context);
    final selected = _selected(games);
    final side = _selectedSide(size, wide);
    final gap = _gap(size);
    return SingleChildScrollView(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SizedBox(
            height: side,
            child: ListView.separated(
              scrollDirection: Axis.horizontal,
              itemCount: games.length,
              separatorBuilder: (_, _) => SizedBox(width: gap),
              itemBuilder: (context, i) {
                final item = games[i];
                final isSelected = item.id == selected.id;
                return Align(
                  alignment: Alignment.topLeft,
                  child: _CinematicTile(
                    model: model,
                    item: item,
                    side: side * (isSelected ? 1 : 0.69),
                    selected: isSelected,
                    labelled: false,
                    onActivate: onActivate,
                  ),
                );
              },
            ),
          ),
          SizedBox(height: wide ? 5 : 11),
          Text(
            selected.game.title,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(
              fontSize: 15,
              fontWeight: FontWeight.w600,
              color: Colors.white,
            ),
          ),
          Text(
            selected.game.title,
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            style: TextStyle(
              fontSize: wide ? (size.height * 0.108).clamp(21.0, 40.0) : 34,
              fontWeight: FontWeight.w700,
              color: Colors.white,
            ),
          ),
          Row(
            children: [
              PlatformBadge(platform: selected.game.platform),
              const SizedBox(width: 8),
              Text(
                selected.game.id,
                style: TextStyle(
                  fontSize: 15,
                  color: Colors.white.withValues(alpha: 0.75),
                ),
              ),
              if (!selected.game.installed) ...[
                const SizedBox(width: 8),
                Flexible(
                  child: Text(
                    s.text('jit.setup.files.missing', 'Files not imported'),
                    maxLines: 1,
                    style: TextStyle(
                      fontSize: 15,
                      color: Colors.white.withValues(alpha: 0.75),
                    ),
                  ),
                ),
              ],
            ],
          ),
          SizedBox(height: wide ? 7 : 12),
          _Actions(model: model, item: selected, onActivate: onActivate),
          const SizedBox(height: 4),
        ],
      ),
    );
  }

  Widget _library(
    BuildContext context,
    Size size,
    bool wide,
    List<GameItem> games,
    List<SectionItem> sections,
  ) {
    final s = StringsScope.of(context);
    final theme = ThemeScope.of(context);
    final gap = _gap(size);
    final columns = ((size.width + gap) / ((wide ? 88 : 74) + gap))
        .floor()
        .clamp(2, 20);
    final side = (size.width - (columns - 1) * gap) / columns;
    final selected = _selected(games);
    return CustomScrollView(
      slivers: [
        SliverGrid(
          gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
            crossAxisCount: columns,
            mainAxisSpacing: gap,
            crossAxisSpacing: gap,
            mainAxisExtent: side + 22,
          ),
          delegate: SliverChildBuilderDelegate(
            (context, i) => _CinematicTile(
              model: model,
              item: games[i],
              side: side,
              selected: games[i].id == selected.id,
              labelled: true,
              onActivate: onActivate,
            ),
            childCount: games.length,
          ),
        ),
        if (sections.isNotEmpty)
          SliverPadding(
            padding: const EdgeInsets.only(top: 12),
            sliver: SliverList.list(
              children: [
                for (final item in sections)
                  InkWell(
                    onTap: () => onActivate(item),
                    child: Padding(
                      padding: const EdgeInsets.all(8),
                      child: Row(
                        children: [
                          Expanded(
                            child: Text(
                              s.text(
                                item.section.titleKey,
                                item.section.fallbackTitle,
                              ),
                              style: const TextStyle(color: Colors.white),
                            ),
                          ),
                          Icon(Icons.chevron_right, color: theme.accent),
                        ],
                      ),
                    ),
                  ),
              ],
            ),
          ),
        SliverToBoxAdapter(
          child: Padding(
            padding: const EdgeInsets.only(top: 16),
            child: _Actions(
              model: model,
              item: selected,
              onActivate: onActivate,
            ),
          ),
        ),
      ],
    );
  }
}

class _Tab extends StatelessWidget {
  const _Tab({
    required this.label,
    required this.selected,
    required this.onTap,
  });

  final String label;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Semantics(
    selected: selected,
    button: true,
    child: GestureDetector(
      onTap: onTap,
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 44),
        child: Center(
          widthFactor: 1,
          child: Text(
            label,
            style: TextStyle(
              fontSize: 21,
              fontWeight: FontWeight.w600,
              color: Colors.white.withValues(alpha: selected ? 1 : 0.51),
            ),
          ),
        ),
      ),
    ),
  );
}

class _CinematicTile extends StatelessWidget {
  const _CinematicTile({
    required this.model,
    required this.item,
    required this.side,
    required this.selected,
    required this.labelled,
    required this.onActivate,
  });

  final HomeModel model;
  final GameItem item;
  final double side;
  final bool selected;
  final bool labelled;
  final ValueChanged<HomeItem> onActivate;

  @override
  Widget build(BuildContext context) {
    final radius = BorderRadius.circular((side * 0.13).clamp(0, 15));
    return Semantics(
      button: true,
      selected: selected,
      label: item.game.title,
      child: HoldToMark(
        onTap: () => selected ? onActivate(item) : model.select(item),
        onDetails: () => openRoute(context, model, 'game:${item.id}'),
        onMark: (playable) async {
          if (await model.markGame(item.game, playable: playable) &&
              context.mounted) {
            await openRoute(context, model, 'report:${item.id}');
          }
        },
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            AnimatedContainer(
              duration: const Duration(milliseconds: 230),
              width: side,
              height: side,
              decoration: BoxDecoration(
                color: Colors.white.withValues(alpha: 0.08),
                borderRadius: radius,
                border: Border.all(
                  color: Colors.white.withValues(alpha: selected ? 1 : 0.16),
                  width: selected ? 3 : 1,
                ),
              ),
              child: ClipRRect(
                borderRadius: radius,
                child: GameCover(host: model.host, game: item.game),
              ),
            ),
            if (labelled) ...[
              const SizedBox(height: 5),
              SizedBox(
                width: side,
                child: Text(
                  item.game.title,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 13,
                    color: Colors.white.withValues(alpha: selected ? 1 : 0.74),
                  ),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _Actions extends StatelessWidget {
  const _Actions({
    required this.model,
    required this.item,
    required this.onActivate,
  });

  final HomeModel model;
  final GameItem item;
  final ValueChanged<HomeItem> onActivate;

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    return Row(
      children: [
        FilledButton.icon(
          style: FilledButton.styleFrom(
            backgroundColor: Colors.white,
            foregroundColor: Colors.black,
            minimumSize: const Size(0, 44),
            padding: const EdgeInsets.symmetric(horizontal: 27),
            textStyle: const TextStyle(
              fontSize: 17,
              fontWeight: FontWeight.w600,
            ),
          ),
          onPressed: () => onActivate(item),
          icon: const Icon(Icons.play_arrow),
          label: Text(s.text('start_game', 'Play')),
        ),
        const SizedBox(width: 10),
        IconButton.filled(
          tooltip: s.text('Сведения', 'Details'),
          style: IconButton.styleFrom(
            backgroundColor: Colors.white.withValues(alpha: 0.19),
            foregroundColor: Colors.white,
            fixedSize: const Size(44, 44),
          ),
          onPressed: () => openRoute(context, model, 'game:${item.id}'),
          icon: const Icon(Icons.more_horiz),
        ),
      ],
    );
  }
}
