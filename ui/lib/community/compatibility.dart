import 'dart:convert';

import 'package:flutter/material.dart';

import '../app_services.dart';
import '../core/platform_variant.dart';
import '../core/strings.dart';
import '../pages/lsx4_page.dart';
import '../theme/theme_scope.dart';
import 'api.dart';
import 'models.dart';
import 'pages.dart';

class TestedGame {
  const TestedGame({
    required this.title,
    required this.platform,
    this.notes = '',
    this.fps = const [],
    this.imageUrl,
    this.detail = '',
  });

  final String title;
  final String platform;
  final String notes;

  final List<int> fps;
  final Uri? imageUrl;

  final String detail;
}

abstract final class TestedGames {
  static Future<List<TestedGame>> load(
    AssetBundle bundle,
    PlatformVariant platform,
  ) async {
    if (platform == PlatformVariant.ios) {
      return parseObservations(
        await bundle.loadString('assets/catalog/ios_observations.json'),
      );
    }
    return parseCatalogue(
      await bundle.loadString('assets/catalog/compatibility_catalog.json'),
      await bundle.loadString('assets/catalog/compatibility_performance.json'),
    );
  }

  static List<TestedGame> parseObservations(String json) => [
    for (final entry
        in (jsonDecode(json) as List<Object?>).cast<Map<String, Object?>>())
      TestedGame(
        title: entry['title'] as String? ?? '',
        platform: (entry['id'] as String? ?? '').startsWith('PPSA')
            ? 'PS5'
            : 'PS4',
        fps: [
          if ((entry['fps'] as num? ?? 0) > 0) (entry['fps'] as num).round(),
        ],
        detail: '${entry['id']} · ${entry['build']}',
      ),
  ];

  static List<TestedGame> parseCatalogue(
    String catalogueJson,
    String performanceJson,
  ) {
    final catalogue = jsonDecode(catalogueJson) as Map<String, Object?>;
    final performance = jsonDecode(performanceJson) as Map<String, Object?>;
    final revision = catalogue['revision'] as String? ?? '';
    final samples =
        (performance['samples'] as Map<String, Object?>? ?? const {});
    final videos = {
      for (final video
          in (performance['videos'] as List<Object?>? ?? const [])
              .cast<Map<String, Object?>>())
        video['id']: video['device'] as String? ?? '',
    };
    return [
      for (final game
          in (catalogue['games'] as List<Object?>).cast<Map<String, Object?>>())
        () {
          final image = game['image'] as String? ?? '';
          final name = image.split('/').last;
          final readings = (samples[name] as List<Object?>? ?? const [])
              .cast<Map<String, Object?>>();
          return TestedGame(
            title: game['title'] as String? ?? '',
            platform: game['platform'] as String? ?? 'PS4',
            notes: game['notes'] as String? ?? '',
            fps: [
              for (final reading in readings) (reading['fps'] as num).round(),
            ],
            imageUrl: image.isEmpty || revision.isEmpty
                ? null
                : Uri.parse(
                    'https://raw.githubusercontent.com/llayerlinux/lsx4/$revision/$image',
                  ),
            detail: readings.isEmpty
                ? ''
                : videos[readings.first['video']] ?? '',
          );
        }(),
    ];
  }
}

class CompatibilityPage extends StatefulWidget {
  const CompatibilityPage({super.key, this.tested});

  final List<TestedGame>? tested;

  @override
  State<CompatibilityPage> createState() => _CompatibilityPageState();
}

class _CompatibilityPageState extends State<CompatibilityPage> {
  final _search = TextEditingController();
  List<CommunityReport> _reports = const [];
  List<TestedGame> _tested = const [];
  Map<String, String> _receipts = const {};
  String? _userId;
  String _result = 'playable';
  bool _mine = false;
  bool _loading = true;
  bool _started = false;
  String _error = '';

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_started) return;
    _started = true;
    final services = AppServices.of(context);
    final tested = widget.tested;
    (tested != null
            ? Future.value(tested)
            : TestedGames.load(
                DefaultAssetBundle.of(context),
                services.platform,
              ))
        .then((games) => mounted ? setState(() => _tested = games) : null);
    _refresh();
  }

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  Future<void> _refresh() async {
    final s = StringsScope.of(context);
    final services = AppServices.of(context);
    setState(() {
      _loading = true;
      _error = '';
    });
    try {
      final session = await services.host.secureSession();
      final receipts = await ReceiptBook(services.host).receipts();
      final reports = await services.community.reports();
      if (!mounted) return;
      setState(() {
        _userId = session?['id'];
        _receipts = receipts;
        _reports = reports;
      });
    } on CommunityFailure catch (failure) {
      if (mounted) {
        setState(() => _error = s.text(failure.messageKey, failure.fallback));
      }
    } catch (_) {
      if (mounted) {
        setState(
          () => _error = s.text(
            'report_error_pages',
            'The shared list could not be loaded. Please retry.',
          ),
        );
      }
    }
    if (mounted) setState(() => _loading = false);
  }

  bool _owns(CommunityReport report) => report.author != null
      ? report.author!.id == _userId
      : _receipts.containsKey(report.id);

  static Set<String> conflicts(List<CommunityReport> reports) {
    final seen = <String, int>{};
    for (final report in reports) {
      final key =
          '${report.platform.toUpperCase()}:${report.titleId.trim().toUpperCase()}';
      if (report.titleId.trim().isEmpty) continue;
      seen[key] =
          (seen[key] ?? 0) |
          (report.result == 'playable'
              ? 1
              : report.result == 'not-playable'
              ? 2
              : 0);
    }
    return {
      for (final entry in seen.entries)
        if (entry.value == 3) entry.key,
    };
  }

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final theme = ThemeScope.of(context);
    final services = AppServices.of(context);
    final query = _search.text.trim().toLowerCase();
    final conflicting = conflicts(_reports);
    final reports = [
      for (final report in _reports)
        if (report.result == _result &&
            (!_mine || _owns(report)) &&
            (query.isEmpty ||
                report.gameTitle.toLowerCase().contains(query) ||
                report.device.toLowerCase().contains(query)))
          report,
    ];
    final tested = [
      for (final game in _tested)
        if (query.isEmpty || game.title.toLowerCase().contains(query)) game,
    ];
    final secondary = TextStyle(
      fontSize: 12,
      color: theme.foreground.withValues(alpha: 0.65),
    );
    final platformName = services.platform == PlatformVariant.ios
        ? 'iOS'
        : 'Android';
    return Lsx4Page(
      title: s.text('menu_compatibility_card', 'Tested compatible games'),
      child: RefreshIndicator(
        onRefresh: _refresh,
        child: ListView(
          children: [
            Text(
              s.format(
                'community_current_version',
                'Current version: {version}',
                named: {'version': services.info.appVersion},
              ),
              style: TextStyle(color: theme.foreground),
            ),
            const SizedBox(height: 8),
            TextField(
              controller: _search,
              onChanged: (_) => setState(() {}),
              decoration: InputDecoration(
                prefixIcon: const Icon(Icons.search),
                hintText: s.text('Поиск игры', 'Search games'),
              ),
            ),
            const SizedBox(height: 8),
            Row(
              children: [
                Expanded(
                  child: SegmentedButton<String>(
                    showSelectedIcon: false,
                    segments: [
                      ButtonSegment(
                        value: 'playable',
                        label: _SegmentLabel(
                          s.text('gold_result_playable', 'Playable'),
                        ),
                      ),
                      ButtonSegment(
                        value: 'not-playable',
                        label: _SegmentLabel(
                          s.text('gold_result_unplayable', 'Unplayable'),
                        ),
                      ),
                    ],
                    selected: {_result},
                    onSelectionChanged: (value) =>
                        setState(() => _result = value.single),
                  ),
                ),
                const SizedBox(width: 8),
                FilterChip(
                  label: Text(s.text('reports_mine', 'Mine')),
                  selected: _mine,
                  onSelected: (value) => setState(() => _mine = value),
                ),
              ],
            ),
            ListTile(
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.people_outline),
              title: Text(s.text('members_title', 'All users')),
              trailing: const Icon(Icons.chevron_right),
              onTap: () => Navigator.of(context).push(
                MaterialPageRoute<void>(builder: (_) => const UsersPage()),
              ),
            ),
            Row(
              children: [
                Expanded(
                  child: Text(
                    s.format(
                      'community_reports_title',
                      '{platform} community reports',
                      named: {'platform': platformName},
                    ),
                    style: TextStyle(
                      fontSize: 17,
                      fontWeight: FontWeight.w600,
                      color: theme.foreground,
                    ),
                  ),
                ),
                if (_loading)
                  const SizedBox.square(
                    dimension: 18,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  ),
                IconButton(
                  tooltip: s.text(
                    'community_refresh',
                    'Refresh community reports',
                  ),
                  icon: const Icon(Icons.refresh),
                  onPressed: _loading ? null : _refresh,
                ),
              ],
            ),
            Text(
              s.text(
                'community_scope_both',
                'User submitted, unverified. Reports include the tested app version.',
              ),
              style: secondary,
            ),
            if (_error.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(
                  _error,
                  style: const TextStyle(color: Colors.orangeAccent),
                ),
              ),
            const SizedBox(height: 8),
            if (reports.isEmpty && !_loading)
              Text(
                query.isEmpty
                    ? s.text('reports_empty', 'No reports yet')
                    : s.text(
                        'community_no_matches',
                        'No matching community reports.',
                      ),
                style: secondary,
              ),
            for (final report in reports) ...[
              ReportRow(report: report),
              if (conflicting.contains(
                '${report.platform.toUpperCase()}:${report.titleId.trim().toUpperCase()}',
              ))
                Padding(
                  padding: const EdgeInsets.only(left: 10, bottom: 8),
                  child: Text(
                    s.text(
                      'community_result_conflict',
                      'Possible conflicting results: this game appears in both sections. Check the reported device.',
                    ),
                    style: const TextStyle(
                      fontSize: 12,
                      color: Colors.orangeAccent,
                    ),
                  ),
                ),
              if (_owns(report))
                Padding(
                  padding: const EdgeInsets.only(left: 10, bottom: 8),
                  child: Text(
                    s.text(
                      'community_mine',
                      'Your report · add screenshot or video',
                    ),
                    style: const TextStyle(
                      fontSize: 12,
                      color: Colors.tealAccent,
                    ),
                  ),
                ),
            ],
            if (_result == 'playable' && !_mine && tested.isNotEmpty) ...[
              const Divider(height: 32),
              Text(
                services.platform == PlatformVariant.ios
                    ? s.text(
                        'community_previous',
                        'Previous iPhone gameplay observations',
                      )
                    : '${s.text('menu_compatibility_card', 'Tested compatible games')} · ${tested.length}',
                style: TextStyle(
                  fontSize: 17,
                  fontWeight: FontWeight.w600,
                  color: theme.foreground,
                ),
              ),
              Text(
                services.platform == PlatformVariant.ios
                    ? s.text(
                        'gold_prior_scope',
                        'Previous gameplay observation, not a full-game guarantee or a new measurement.',
                      )
                    : s.text(
                        'menu_fps_sample_scope',
                        'Individual gameplay HUD readings, not an average or a benchmark.',
                      ),
                style: secondary,
              ),
              const SizedBox(height: 8),
              for (final game in tested) _TestedRow(game: game),
            ],
            const SizedBox(height: 24),
          ],
        ),
      ),
    );
  }
}

class _TestedRow extends StatelessWidget {
  const _TestedRow({required this.game});

  final TestedGame game;

  @override
  Widget build(BuildContext context) {
    final theme = ThemeScope.of(context);
    final secondary = TextStyle(
      fontSize: 12,
      color: theme.foreground.withValues(alpha: 0.7),
    );
    final image = game.imageUrl;
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: PageCard(
        padding: const EdgeInsets.all(10),
        child: Row(
          children: [
            ClipRRect(
              borderRadius: BorderRadius.circular(8),
              child: SizedBox(
                width: 64,
                height: 40,
                child: image == null
                    ? const Icon(Icons.videogame_asset_outlined)
                    : Image.network(
                        image.toString(),
                        fit: BoxFit.cover,
                        errorBuilder: (_, _, _) =>
                            const Icon(Icons.videogame_asset_outlined),
                      ),
              ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    game.title,
                    style: TextStyle(fontSize: 15, color: theme.foreground),
                  ),
                  Text(
                    [
                      game.platform,
                      if (game.detail.isNotEmpty) game.detail,
                    ].join(' · '),
                    style: secondary,
                  ),
                  if (game.notes.isNotEmpty) Text(game.notes, style: secondary),
                ],
              ),
            ),
            if (game.fps.isNotEmpty)
              Text(
                '${game.fps.join(' / ')} FPS',
                style: TextStyle(color: theme.accent),
              ),
          ],
        ),
      ),
    );
  }
}

class _SegmentLabel extends StatelessWidget {
  const _SegmentLabel(this.text);

  final String text;

  @override
  Widget build(BuildContext context) => FittedBox(
    fit: BoxFit.scaleDown,
    child: Text(text, maxLines: 1, softWrap: false),
  );
}
