import 'dart:convert';

import 'package:flutter/material.dart';

import '../app_services.dart';
import '../core/platform_variant.dart';
import '../core/strings.dart';
import '../host/host_api.dart';
import 'api.dart';
import 'models.dart';

class UpdateInfo {
  const UpdateInfo({
    required this.show,
    required this.latestVersion,
    this.releasedAt,
    this.url,
    this.notes = const {},
  });

  factory UpdateInfo.fromJson(Map<String, Object?> json) => UpdateInfo(
    show: json['show'] as bool? ?? false,
    latestVersion: json['latestVersion'] as String? ?? '',
    releasedAt: json['releasedAt'] as String?,
    url: json['url'] is String ? safeLink(json['url'] as String) : null,
    notes: ((json['notes'] as Map<String, Object?>?) ?? const {}).map(
      (key, value) => MapEntry(key, '$value'),
    ),
  );

  final bool show;
  final String latestVersion;
  final String? releasedAt;
  final Uri? url;
  final Map<String, String> notes;

  String get dismissKey => '$latestVersion|${releasedAt ?? ''}';
}

abstract final class UpdatePolicy {
  static const maxFeedBytes = 64000;

  static UpdateInfo? fromFeed(String body, PlatformVariant platform) {
    if (utf8.encode(body).length > maxFeedBytes) return null;
    final Object? feed;
    try {
      feed = jsonDecode(body);
    } on FormatException {
      return null;
    }
    if (feed is! Map<String, Object?> || feed['version'] != 1) return null;
    final entry = feed[platform == PlatformVariant.ios ? 'ios' : 'android'];
    return entry is Map<String, Object?> ? UpdateInfo.fromJson(entry) : null;
  }

  static List<int>? components(String value) {
    final parts = value.split('.');
    if (parts.isEmpty || parts.length > 6) return null;
    final numbers = <int>[];
    for (final part in parts) {
      final number = int.tryParse(part);
      if (number == null || number < 0) return null;
      numbers.add(number);
    }
    return numbers;
  }

  static bool isNewer(
    UpdateInfo info, {
    required String current,
    DateTime? built,
  }) {
    if (!info.show) return false;
    final latest = components(info.latestVersion),
        installed = components(current);
    if (latest != null && installed != null) {
      for (
        var i = 0;
        i <
            (latest.length > installed.length
                ? latest.length
                : installed.length);
        i++
      ) {
        final a = i < installed.length ? installed[i] : 0,
            b = i < latest.length ? latest[i] : 0;
        if (a != b) return a < b;
      }
      return false;
    }
    if (info.latestVersion == current) return false;
    final released = info.releasedAt == null
        ? null
        : DateTime.tryParse(info.releasedAt!);
    return released != null && built != null && released.isAfter(built);
  }
}

extension UpdateCheck on CommunityApi {
  Future<UpdateInfo?> availableUpdate(HostInfo info) async {
    final body = await fetchText(
      'api/updates',
      maximum: UpdatePolicy.maxFeedBytes,
    );
    final update = body == null ? null : UpdatePolicy.fromFeed(body, platform);
    if (update == null) return null;
    return UpdatePolicy.isNewer(
          update,
          current: info.appVersion,
          built: DateTime.tryParse(info.buildDate ?? ''),
        )
        ? update
        : null;
  }
}

class UpdatePrompt extends StatefulWidget {
  const UpdatePrompt({
    super.key,
    required this.child,
    this.delay = const Duration(seconds: 2),
  });

  static const dismissedPreference = 'ui.updateDismissed';

  final Widget child;
  final Duration delay;

  @override
  State<UpdatePrompt> createState() => _UpdatePromptState();
}

class _UpdatePromptState extends State<UpdatePrompt> {
  bool _started = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final services = AppServices.of(context);
    if (_started || !services.info.can('updateCheck')) return;
    _started = true;
    Future<void>.delayed(widget.delay, _check);
  }

  Future<void> _check() async {
    if (!mounted) return;
    final services = AppServices.of(context);
    final UpdateInfo? update;
    try {
      update = await services.community.availableUpdate(services.info);
    } catch (_) {
      return;
    }
    if (update == null || !mounted) return;
    final dismissed = (await services.host.preferences([
      UpdatePrompt.dismissedPreference,
    ]))[UpdatePrompt.dismissedPreference];
    if (dismissed == update.dismissKey || !mounted) return;
    final s = StringsScope.of(context);
    final language = s.locale.split('-').first;
    final lines = [
      s.format(
        'update_available_version',
        'Version {version}',
        named: {'version': update.latestVersion},
      ),
      if (update.releasedAt case final released?
          when DateTime.tryParse(released) != null)
        s.format(
          'update_available_date',
          'Released {date}',
          named: {
            'date': MaterialLocalizations.of(context)
                .formatMediumDate(DateTime.parse(released).toLocal()),
          },
        ),
      s.format(
        'update_available_installed',
        'Installed: {version}',
        named: {'version': services.info.appVersion},
      ),
      if ((update.notes[language] ?? update.notes['en'] ?? '').isNotEmpty)
        '\n${update.notes[language] ?? update.notes['en']}',
    ];
    final open = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(s.text('update_available_title', 'Update available')),
        content: Text(lines.join('\n')),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: Text(s.text('update_later', 'Later')),
          ),
          if (update!.url != null)
            FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: Text(s.text('update_open', 'Open release')),
            ),
        ],
      ),
    );
    await services.host.setPreference(
      UpdatePrompt.dismissedPreference,
      update.dismissKey,
    );
    if (open == true && update.url != null) {
      await services.host
          .openUrl(update.url.toString())
          .catchError((Object _) {});
    }
  }

  @override
  Widget build(BuildContext context) => widget.child;
}
