import 'dart:typed_data';

import 'package:flutter/material.dart';

import '../app_services.dart';
import '../core/strings.dart';
import '../host/host_api.dart';
import '../pages/lsx4_page.dart';
import '../theme/theme_scope.dart';
import 'widgets.dart';

class SharingPage extends StatefulWidget {
  const SharingPage({super.key});

  static const reports = 'community.sharing';
  static const crashReports = 'diagnostics.crashReports';

  @override
  State<SharingPage> createState() => _SharingPageState();
}

class _SharingPageState extends State<SharingPage> {
  Map<String, Object?>? _values;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_values != null) return;
    _values = const {};
    AppServices.of(context).host
        .preferences([SharingPage.reports, SharingPage.crashReports])
        .then((values) {
          if (mounted) setState(() => _values = values);
        });
  }

  void _set(String key, bool value) {
    setState(() => _values = {...?_values, key: value});
    AppServices.of(context).host.setPreference(key, value);
  }

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final info = AppServices.of(context).info;
    final values = _values ?? const {};
    final reports = info.can('sharing.reports');
    return Lsx4Page(
      title: reports
          ? s.text('sharing_title', 'Send data to server')
          : s.text('server_data_title', 'Data sharing'),
      child: ListView(
        children: [
          if (reports) ...[
            SettingsSection(
              children: [
                SettingsSwitch(
                  title: s.text(
                    'sharing_toggle',
                    'Send Playable / Unplayable reports',
                  ),
                  value: values[SharingPage.reports] as bool? ?? true,
                  onChanged: (value) => _set(SharingPage.reports, value),
                ),
              ],
            ),
            SettingsHint(
              s.text(
                'sharing_instructions',
                'Choose Library view → List. Hold a game for 4 seconds and release for Unplayable, or hold for 5 seconds for Playable. You can also use the game menu. The first public report asks for confirmation.',
              ),
            ),
            SettingsHint(
              s.text(
                'sharing_scope',
                'Playable appears in the app and on lsx45.app; Unplayable appears only on the website.',
              ),
            ),
            SettingsHint(
              s.text(
                'sharing_off_explanation',
                'When sending is off, marks stay on this iPhone and report or attachment changes are not sent. You can still read the shared list. Existing public reports remain available.',
              ),
            ),
            if (!info.can('crashReporting'))
              SettingsHint(
                s.text(
                  'sharing_no_diagnostics',
                  'This build does not upload crash reports, diagnostic events, system metrics, logs, game files, saves or pairing files.',
                ),
              ),
          ],
          if (info.can('crashReporting')) ...[
            SettingsSection(
              children: [
                SettingsSwitch(
                  title: s.text(
                    info.can('crashReportingOptIn')
                        ? 'crash_share_label'
                        : 'firebase_diagnostics',
                    info.can('crashReportingOptIn')
                        ? 'Send crash reports'
                        : 'Send error reports to Firebase Crashlytics',
                  ),
                  value:
                      values[SharingPage.crashReports] as bool? ??
                      !info.can('crashReportingOptIn'),
                  onChanged: (value) => _set(SharingPage.crashReports, value),
                ),
              ],
            ),
            SettingsHint(
              s.text(
                info.can('crashReportingOptIn')
                    ? 'crash_share_scope'
                    : 'firebase_diagnostics_hint',
                info.can('crashReportingOptIn')
                    ? 'Optional. Firebase Crashlytics receives technical crash data, the game ID and memory warnings. Game files, saves and pairing files are not sent.'
                    : 'Helps diagnose launch and graphics errors.',
              ),
            ),
            Padding(
              padding: const EdgeInsets.only(top: 12),
              child: OutlinedButton(
                onPressed: () =>
                    AppServices.of(context).host
                        .openUrl('https://lsx4.app/privacy/'),
                child: Text(s.text('firebase_privacy', 'Privacy policy')),
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class HiddenGamesPage extends StatefulWidget {
  const HiddenGamesPage({super.key});

  @override
  State<HiddenGamesPage> createState() => _HiddenGamesPageState();
}

class _HiddenGamesPageState extends State<HiddenGamesPage> {
  List<GameEntry>? _games;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_games == null) _load();
  }

  Future<void> _load() async {
    final games = await AppServices.of(context).host.hiddenGames();
    if (mounted) setState(() => _games = games);
  }

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final theme = ThemeScope.of(context);
    final host = AppServices.of(context).host;
    final games = _games;
    return Lsx4Page(
      title: s.text('game_hidden_title', 'Hidden games'),
      child: games == null
          ? const Center(child: CircularProgressIndicator())
          : games.isEmpty
          ? Center(
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(
                    Icons.visibility_outlined,
                    size: 40,
                    color: theme.foreground.withValues(alpha: 0.6),
                  ),
                  const SizedBox(height: 8),
                  Text(
                    s.text('game_hidden_empty', 'No hidden games'),
                    style: TextStyle(color: theme.foreground),
                  ),
                ],
              ),
            )
          : ListView(
              children: [
                for (final game in games)
                  PageCard(
                    padding: const EdgeInsets.all(10),
                    child: Row(
                      children: [
                        ClipRRect(
                          borderRadius: BorderRadius.circular(8),
                          child: SizedBox.square(
                            dimension: 44,
                            child: FutureBuilder<Uint8List?>(
                              future: host.artwork(game.id),
                              builder: (context, snapshot) =>
                                  snapshot.data == null
                                  ? const Icon(Icons.videogame_asset_outlined)
                                  : Image.memory(
                                      snapshot.data!,
                                      fit: BoxFit.cover,
                                    ),
                            ),
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                game.title,
                                style: TextStyle(
                                  fontSize: 15,
                                  color: theme.foreground,
                                ),
                              ),
                              Text(
                                game.id,
                                style: TextStyle(
                                  fontSize: 12,
                                  color: theme.foreground.withValues(
                                    alpha: 0.65,
                                  ),
                                ),
                              ),
                            ],
                          ),
                        ),
                        OutlinedButton(
                          onPressed: () async {
                            await host.restoreGame(game.id);
                            await _load();
                          },
                          child: Text(s.text('game_restore', 'Restore')),
                        ),
                      ],
                    ),
                  ),
              ],
            ),
    );
  }
}
