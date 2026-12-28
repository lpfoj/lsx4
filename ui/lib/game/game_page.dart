import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../app_services.dart';
import '../core/platform_variant.dart';
import '../core/strings.dart';
import '../home/home_model.dart';
import '../host/host_api.dart';
import '../pages/lsx4_page.dart';
import '../routes.dart';
import '../settings/catalogs.dart';
import '../settings/settings_pages.dart';
import '../settings/widgets.dart';
import '../theme/theme_scope.dart';

String formatBytes(int bytes) {
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  var value = bytes.toDouble();
  var unit = 0;
  while (value >= 1000 && unit < units.length - 1) {
    value /= 1000;
    unit++;
  }
  return unit == 0
      ? '$bytes B'
      : '${value.toStringAsFixed(value >= 100 ? 0 : 1)} ${units[unit]}';
}

class GamePage extends StatefulWidget {
  const GamePage({
    super.key,
    required this.model,
    required this.gameId,
    this.patches,
  });

  final HomeModel model;
  final String gameId;

  final PatchCatalogue? patches;

  static String notesKey(String gameId) => 'ui.notes.$gameId';

  @override
  State<GamePage> createState() => _GamePageState();
}

class _GamePageState extends State<GamePage> {
  final _notes = TextEditingController();
  Future<Uint8List?>? _hero;
  PatchGame? _patchGame;
  bool _closing = false;

  @override
  void initState() {
    super.initState();
    widget.model.addListener(_libraryChanged);
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_hero != null) return;
    final host = AppServices.of(context).host;
    _hero = host.artwork(widget.gameId, hero: true);
    host.preferences([GamePage.notesKey(widget.gameId)]).then((values) {
      if (mounted) {
        _notes.text = values[GamePage.notesKey(widget.gameId)] as String? ?? '';
      }
    });
    final patches = widget.patches;
    (patches != null
            ? Future.value(patches)
            : PatchCatalogue.load(DefaultAssetBundle.of(context)))
        .then((catalogue) {
          if (mounted) {
            setState(() => _patchGame = catalogue.forTitle(widget.gameId));
          }
        });
  }

  void _libraryChanged() {
    if (_closing || !mounted || widget.model.gameById(widget.gameId) != null) {
      return;
    }
    _closing = true;
    Navigator.of(context).maybePop();
  }

  @override
  void dispose() {
    widget.model.removeListener(_libraryChanged);
    _notes.dispose();
    super.dispose();
  }

  Future<void> _push(Widget page) =>
      Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => page));

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final theme = ThemeScope.of(context);
    final services = AppServices.of(context);
    return ListenableBuilder(
      listenable: widget.model,
      builder: (context, _) {
        final game = widget.model.gameById(widget.gameId);
        if (game == null) {
          return Lsx4Page(title: widget.gameId, child: const SizedBox.shrink());
        }
        final ps5 = game.platform == ConsolePlatform.ps5;

        final retro = game.platform.retro;
        final nativeSettings =
            services.info.can('game.nativeSettings') ||
            (ps5 && services.info.can('game.ps5Settings'));
        final patchList =
            _patchGame?.list('android', services.platform) ??
            const <GamePatch>[];
        final communityList =
            _patchGame?.list('community', services.platform) ??
            const <GamePatch>[];
        return Lsx4Page(
          title: game.title,
          child: ListView(
            children: [
              SizedBox(
                height: 150,
                child: FutureBuilder<Uint8List?>(
                  future: _hero,
                  builder: (context, snapshot) => snapshot.data == null
                      ? Icon(
                          Icons.videogame_asset_outlined,
                          size: 64,
                          color: theme.foreground.withValues(alpha: 0.5),
                        )
                      : ClipRRect(
                          borderRadius: BorderRadius.circular(16),
                          child: Image.memory(
                            snapshot.data!,
                            fit: BoxFit.contain,
                          ),
                        ),
                ),
              ),
              const SizedBox(height: 12),
              if (game.installed)
                Padding(
                  padding: const EdgeInsets.only(bottom: 16),
                  child: FilledButton.icon(
                    icon: const Icon(Icons.play_arrow),
                    label: Text(s.text('start_game', 'Play')),
                    onPressed: () {
                      Navigator.of(context).maybePop();
                      widget.model.launch(game);
                    },
                  ),
                ),
              SettingsSection(
                children: [
                  SettingsInfo(title: 'TITLE_ID', value: game.id),
                  SettingsInfo(
                    title: s.text('Файлы', 'Files'),
                    value: game.installed
                        ? '✓'
                        : s.text(
                            'jit.setup.files.missing',
                            'Files not imported',
                          ),
                  ),
                  if (game.sizeBytes > 0)
                    SettingsInfo(
                      title: s.text('gold_size', 'Size'),
                      value: formatBytes(game.sizeBytes),
                    ),
                ],
              ),
              if (game.observedFps case final fps?)
                SettingsSection(
                  title:
                      '${services.platform == PlatformVariant.ios ? 'iPhone' : 'Android'} · ${game.platform.label}',
                  footer: s.text(
                    'gold_prior_scope',
                    'Previous gameplay observation, not a full-game guarantee or a new measurement.',
                  ),
                  children: [
                    SettingsInfo(title: 'FPS', value: fps.toStringAsFixed(1)),
                  ],
                ),
              if (!retro)
                SettingsSection(
                  children: [
                    if (!ps5)
                      SettingsLink(
                        icon: Icons.auto_fix_high,
                        title: s.text(
                          'category_managed_optimizations',
                          'Managed optimizations',
                        ),
                        onTap: () => _push(
                          ManagedOptimizationsPage(
                            titleId: game.id,
                            gameTitle: game.title,
                          ),
                        ),
                      ),
                    if (!ps5 &&
                        (patchList.isNotEmpty || communityList.isNotEmpty))
                      SettingsLink(
                        icon: Icons.build_outlined,
                        title: s.text('patches_title', 'Game patches'),
                        onTap: () => _push(PatchGamePage(game: _patchGame!)),
                      ),
                    if (nativeSettings)
                      SettingsLink(
                        icon: Icons.tune,
                        title: s.text('report_game_settings', 'Game settings'),
                        onTap: () =>
                            services.host.openNative('gameSettings:${game.id}'),
                      ),
                  ],
                ),
              SettingsSection(
                title: s.text('gold_your_result', 'Your result'),
                children: [
                  SettingsChoice<ReportStatus>(
                    title: s.text('game_status', 'Status'),
                    value: game.status,
                    options: [
                      (
                        ReportStatus.unknown,
                        s.text('game_status_unclassified', 'Unclassified'),
                      ),
                      (
                        ReportStatus.playable,
                        s.text('game_status_supported', 'Playable'),
                      ),
                      (
                        ReportStatus.unplayable,
                        s.text('game_status_unsupported', 'Unplayable'),
                      ),
                    ],

                    onChanged: (status) async {
                      await widget.model.setStatus(game, status);
                      if (status != ReportStatus.unknown &&
                          !retro &&
                          context.mounted) {
                        await openRoute(
                          context,
                          widget.model,
                          'report:${game.id}',
                        );
                      }
                    },
                  ),
                  Padding(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 16,
                      vertical: 4,
                    ),
                    child: TextField(
                      controller: _notes,
                      minLines: 2,
                      maxLines: 6,
                      maxLength: 1200,
                      maxLengthEnforcement: MaxLengthEnforcement.enforced,
                      decoration: InputDecoration(
                        labelText: s.text(
                          'gold_report_notes',
                          'Gameplay notes',
                        ),
                      ),
                      onChanged: (text) => services.host.setPreference(
                        GamePage.notesKey(game.id),
                        text.isEmpty ? null : text,
                      ),
                    ),
                  ),
                  if (!retro)
                    SettingsLink(
                      icon: Icons.send_outlined,
                      title: s.text(
                        'public_report_title',
                        'Report a game result',
                      ),
                      onTap: () =>
                          openRoute(context, widget.model, 'report:${game.id}'),
                    ),
                ],
              ),
              SettingsSection(
                children: [
                  ListTile(
                    leading: const Icon(
                      Icons.delete_outline,
                      color: Colors.redAccent,
                    ),
                    title: Text(
                      s.text('game_remove_confirm', 'Remove'),
                      style: const TextStyle(color: Colors.redAccent),
                    ),
                    onTap: () => services.host.openNative('remove:${game.id}'),
                  ),
                ],
              ),
            ],
          ),
        );
      },
    );
  }
}
