import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../app_services.dart';
import '../core/strings.dart';
import '../game/game_page.dart';
import '../home/home_model.dart';
import '../host/host_api.dart';
import '../pages/lsx4_page.dart';
import '../settings/widgets.dart';
import '../theme/theme_scope.dart';
import 'api.dart';
import 'models.dart';

class ReportPage extends StatefulWidget {
  const ReportPage({super.key, required this.game, required this.model});

  final GameEntry game;
  final HomeModel model;

  @override
  State<ReportPage> createState() => _ReportPageState();
}

class _ReportPageState extends State<ReportPage> {
  final _notes = TextEditingController();
  final _fps = TextEditingController();
  final _device = TextEditingController();
  final _gpu = TextEditingController();
  final _version = TextEditingController();
  ReportResult? _result;
  bool _consent = false;
  bool _sending = false;
  bool _loaded = false;
  bool _sharing = true;
  Map<String, Object?> _context = const {};
  String _error = '';
  CommunityReport? _published;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_loaded) return;
    _loaded = true;
    final services = AppServices.of(context);
    _version.text = services.info.appVersion;
    _result = switch (widget.game.status) {
      ReportStatus.playable => ReportResult.playable,
      ReportStatus.unplayable => ReportResult.notPlayable,
      ReportStatus.unknown => null,
    };
    Future.wait([
      services.host.reportContext(),
      services.host.preferences([GamePage.notesKey(widget.game.id)]),
    ]).then((values) {
      if (!mounted) return;
      final report = values[0];
      setState(() {
        _context = report;
        _sharing = report['sharing'] as bool? ?? true;
        _device.text = report['device'] as String? ?? '';
        _gpu.text =
            (report['hardware'] as Map<Object?, Object?>?)?['gpu'] as String? ??
            '';
        _notes.text =
            values[1][GamePage.notesKey(widget.game.id)] as String? ?? '';
      });
    });
  }

  @override
  void dispose() {
    for (final controller in [_notes, _fps, _device, _gpu, _version]) {
      controller.dispose();
    }
    super.dispose();
  }

  bool get _ready =>
      _sharing &&
      _consent &&
      _result != null &&
      _notes.text.trim().length >= 10 &&
      _device.text.trim().length >= 2 &&
      _version.text.trim().isNotEmpty;

  Future<void> _send() async {
    final s = StringsScope.of(context);
    final services = AppServices.of(context);
    final result = _result;
    if (result == null) return;
    setState(() {
      _sending = true;
      _error = '';
    });
    final hardware = (_context['hardware'] as Map<Object?, Object?>?)?.map(
      (key, value) => MapEntry('$key', value),
    );
    try {
      final report = await services.community.publish(
        ReportDraft(
          gameTitle: widget.game.title,
          titleId: widget.game.id,
          platform: widget.game.platform == ConsolePlatform.ps5 ? 'PS5' : 'PS4',
          device: _device.text.trim(),
          osVersion: _context['osVersion'] as String? ?? '',
          appVersion: _version.text.trim(),
          result: result,
          notes: _notes.text,
          fps: _fps.text,
          consent: _consent,
          executionMode: _context['executionMode'] as String? ?? '',
          hardware: hardware == null
              ? null
              : {
                  ...hardware,
                  'gpu': _gpu.text.trim(),
                  'modelName': _device.text.trim(),
                },
        ),
        ReceiptBook(services.host),
      );

      if (result == ReportResult.playable ||
          result == ReportResult.notPlayable) {
        await widget.model.setStatus(
          widget.game,
          result == ReportResult.playable
              ? ReportStatus.playable
              : ReportStatus.unplayable,
        );
      }
      await services.host.setPreference(
        GamePage.notesKey(widget.game.id),
        _notes.text.trim(),
      );
      if (mounted) setState(() => _published = report);
    } on CommunityFailure catch (failure) {
      if (mounted) {
        setState(() => _error = s.text(failure.messageKey, failure.fallback));
      }
    } catch (_) {
      if (mounted) {
        setState(
          () => _error = s.text(
            'report_error_server',
            'The server could not confirm this change. Try again.',
          ),
        );
      }
    }
    if (mounted) setState(() => _sending = false);
  }

  String _label(Strings s, ReportResult? result) => switch (result) {
    null => s.text('gold_result_choose', 'Choose the observed result'),
    ReportResult.playable => s.text('gold_result_playable', 'Playable'),
    ReportResult.notPlayable => s.text('gold_result_unplayable', 'Unplayable'),
    ReportResult.lowFps => s.text('public_report_results.2', 'Low FPS'),
    ReportResult.inGame => s.text(
      'public_report_results.4',
      'In game, not yet Playable',
    ),
  };

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final theme = ThemeScope.of(context);
    final services = AppServices.of(context);
    final current = services.info.appVersion;
    final game = widget.game;
    final heading = SettingsSection(
      children: [
        SettingsInfo(
          title: game.title,
          value:
              '${game.id} · ${game.platform == ConsolePlatform.ps5 ? 'PS5' : 'PS4'}',
        ),
      ],
    );
    if (_published != null) {
      return Lsx4Page(
        title: s.text('public_report_title', 'Report a game result'),
        child: ListView(
          children: [
            heading,
            PageCard(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      const Icon(Icons.check_circle, color: Colors.tealAccent),
                      const SizedBox(width: 8),
                      Text(
                        s.text('public_report_sent', 'Report published'),
                        style: TextStyle(color: theme.foreground, fontSize: 16),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Text(
                    s.text(
                      'report_published_both',
                      'The result is visible in its community section in the app and on lsx45.app.',
                    ),
                    style: TextStyle(
                      color: theme.foreground.withValues(alpha: 0.8),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      );
    }
    InputDecoration field(String label) => InputDecoration(labelText: label);
    return Lsx4Page(
      title: s.text('public_report_title', 'Report a game result'),
      child: AbsorbPointer(
        absorbing: _sending,
        child: ListView(
          children: [
            heading,
            SettingsSection(
              title: s.text('report_result_section', 'Your result'),
              children: [
                SettingsChoice<ReportResult?>(
                  title: s.text('game_status', 'Result'),
                  value: _result,
                  options: [
                    (null, _label(s, null)),
                    for (final result in ReportResult.offeredOn(
                      services.platform,
                    ))
                      (result, _label(s, result)),
                  ],
                  onChanged: (value) => setState(() => _result = value),
                ),
                Padding(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 16,
                    vertical: 4,
                  ),
                  child: Column(
                    children: [
                      TextField(
                        controller: _fps,
                        keyboardType: const TextInputType.numberWithOptions(
                          decimal: true,
                        ),
                        decoration: field(
                          s.text('report_fps_optional', 'FPS (optional)'),
                        ),
                      ),
                      TextField(
                        controller: _notes,
                        minLines: 3,
                        maxLines: 8,
                        maxLength: 1200,
                        maxLengthEnforcement: MaxLengthEnforcement.enforced,
                        onChanged: (_) => setState(() {}),

                        decoration: InputDecoration(
                          hintText: s.text(
                            'public_report_notes',
                            'Describe gameplay or the problem (10–1200 characters)',
                          ),
                          hintMaxLines: 3,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
            SettingsSection(
              title: s.text('report_device_section', 'Device and app version'),
              footer: s.text(
                'report_edit_metadata',
                'Device and GPU are filled automatically and can be edited. When editing a report, its original app version is kept.',
              ),
              children: [
                Padding(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 16,
                    vertical: 4,
                  ),
                  child: Column(
                    children: [
                      TextField(
                        controller: _device,
                        onChanged: (_) => setState(() {}),
                        decoration: field(s.text('device_model', 'Device')),
                      ),
                      if (_context['hardware'] != null)
                        TextField(controller: _gpu, decoration: field('GPU')),
                      TextField(
                        controller: _version,
                        autocorrect: false,
                        onChanged: (_) => setState(() {}),
                        decoration: field(s.text('version', 'Version')),
                      ),
                    ],
                  ),
                ),
                if (_version.text != current)
                  SettingsLink(
                    icon: Icons.restore,
                    title: s.format(
                      'report_use_current',
                      'Use current version ({version})',
                      named: {'version': current},
                    ),
                    onTap: () => setState(() => _version.text = current),
                  ),
              ],
            ),
            SettingsSection(
              children: [
                SettingsSwitch(
                  title: s.text(
                    'public_report_consent',
                    'Publish this game, device model, CPU, RAM, GPU, screen size, app version, result and comment in the community lists. No logs, saves or unique device identifier are sent.',
                  ),
                  value: _consent,
                  onChanged: (value) => setState(() => _consent = value),
                ),
              ],
            ),

            if (!_sharing && services.info.can('sharing.reports'))
              SettingsHint(
                s.text(
                  'sharing_off_message',
                  'Sending is off. Marks are saved on this iPhone. Enable report sharing in Settings to publish.',
                ),
              ),
            if (_error.isNotEmpty)
              Padding(
                padding: const EdgeInsets.all(12),
                child: Text(
                  _error,
                  style: const TextStyle(color: Colors.orangeAccent),
                ),
              ),
            Padding(
              padding: const EdgeInsets.all(16),
              child: FilledButton.icon(
                icon: _sending
                    ? const SizedBox(
                        width: 18,
                        height: 18,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.send),
                label: Text(
                  _sending
                      ? s.text('public_report_sending', 'Sending…')
                      : s.text('public_report_send', 'Send public report'),
                ),
                onPressed: _ready && !_sending ? _send : null,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
