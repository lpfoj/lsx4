import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:lsx4_ui/app_services.dart';
import 'package:lsx4_ui/community/api.dart';
import 'package:lsx4_ui/community/updates.dart';
import 'package:lsx4_ui/core/edition.dart';
import 'package:lsx4_ui/core/platform_variant.dart';
import 'package:lsx4_ui/core/strings.dart';
import 'package:lsx4_ui/host/host_api.dart';
import 'package:lsx4_ui/host/preview_host.dart';
import 'package:lsx4_ui/theme/catalog.dart';
import 'package:lsx4_ui/theme/theme_scope.dart';

String _feed({
  String latest = '128.9940',
  String? url = 'https://github.com/lpfoj/lsx4/releases/tag/ios-jit-128.9940',
}) => jsonEncode({
  'version': 1,
  'ios': {
    'show': true,
    'latestVersion': latest,
    'releasedAt': '2026-11-20',
    'url': ?url,
    'notes': {'en': 'Faster Bloodborne'},
  },
  'android': {'show': false, 'latestVersion': '0.1.16'},
});

void main() {
  test('feed: version 1 only, the platform entry, numeric comparison, dates for other versions', () {
    expect(
      UpdatePolicy.fromFeed(
        '{"version":2,"ios":{"show":true,"latestVersion":"1"}}',
        PlatformVariant.ios,
      ),
      isNull,
    );
    final ios = UpdatePolicy.fromFeed(_feed(), PlatformVariant.ios)!;
    expect(ios.latestVersion, '128.9940');
    expect(
      UpdatePolicy.fromFeed(_feed(), PlatformVariant.android)!.show,
      isFalse,
    );
    expect(UpdatePolicy.isNewer(ios, current: '128.9934'), isTrue);
    expect(UpdatePolicy.isNewer(ios, current: '128.9940'), isFalse);
    expect(UpdatePolicy.isNewer(ios, current: '129'), isFalse);
    const named = UpdateInfo(
      show: true,
      latestVersion: 'gold-b',
      releasedAt: '2026-11-20',
    );
    expect(
      UpdatePolicy.isNewer(
        named,
        current: 'gold-a',
        built: DateTime.utc(2026, 11, 1),
      ),
      isTrue,
    );
    expect(
      UpdatePolicy.isNewer(
        named,
        current: 'gold-a',
        built: DateTime.utc(2026, 12, 1),
      ),
      isFalse,
    );
    expect(
      UpdatePolicy.fromFeed(
        _feed(url: 'http://example.com'),
        PlatformVariant.ios,
      )!.url,
      isNull,
    );
  });

  Widget harness(PreviewHost host, String feed, Set<String> capabilities) {
    final community = CommunityApi(
      host: host,
      platform: PlatformVariant.ios,
      client: MockClient(
        (request) async => request.url.path == '/api/updates'
            ? http.Response(feed, 200)
            : http.Response('', 404),
      ),
    );
    return StringsScope(
      strings: Strings(const {'en': {}}, 'en'),
      child: ThemeScope(
        theme: themeCatalogue.first,
        child: AppServices(
          host: host,
          platform: PlatformVariant.ios,
          edition: Edition.free,
          community: community,
          info: HostInfo(
            appVersion: '128.9934',
            locale: 'en',
            capabilities: capabilities,
          ),
          child: const MaterialApp(
            home: UpdatePrompt(
              delay: Duration.zero,
              child: Scaffold(body: Text('home')),
            ),
          ),
        ),
      ),
    );
  }

  testWidgets(
    'the prompt opens the release once; later remembers the dismissal',
    (tester) async {
      final host = PreviewHost();
      await tester.pumpWidget(harness(host, _feed(), {'updateCheck'}));
      await tester.pumpAndSettle();
      expect(find.text('Update available'), findsOneWidget);
      expect(find.textContaining('Faster Bloodborne'), findsOneWidget);
      await tester.tap(find.text('Open release'));
      await tester.pumpAndSettle();
      expect(host.opened, [
        'https://github.com/lpfoj/lsx4/releases/tag/ios-jit-128.9940',
      ]);
      expect(
        (await host.preferences([UpdatePrompt.dismissedPreference]))
            .values
            .single,
        '128.9940|2026-11-20',
      );

      await tester.pumpWidget(const SizedBox());
      await tester.pumpWidget(harness(host, _feed(), {'updateCheck'}));
      await tester.pumpAndSettle();
      expect(find.text('Update available'), findsNothing);
    },
  );

  testWidgets(
    'hosts without updateCheck never ask (Android: Google Play updates the app)',
    (tester) async {
      await tester.pumpWidget(harness(PreviewHost(), _feed(), const {}));
      await tester.pumpAndSettle();
      expect(find.text('Update available'), findsNothing);
    },
  );
}
