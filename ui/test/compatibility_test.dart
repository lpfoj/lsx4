import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:lsx4_ui/app_services.dart';
import 'package:lsx4_ui/community/api.dart';
import 'package:lsx4_ui/community/compatibility.dart';
import 'package:lsx4_ui/core/edition.dart';
import 'package:lsx4_ui/core/platform_variant.dart';
import 'package:lsx4_ui/core/strings.dart';
import 'package:lsx4_ui/host/host_api.dart';
import 'package:lsx4_ui/host/preview_host.dart';
import 'package:lsx4_ui/theme/catalog.dart';
import 'package:lsx4_ui/theme/theme_scope.dart';

const _mineId = '1763600000000-0f0e0d0c-0b0a-4908-8706-050403020100';

Map<String, Object?> _report(
  String id,
  String title,
  String titleId,
  String result,
  String device,
) => {
  'id': id,
  'gameTitle': title,
  'titleId': titleId,
  'platform': 'PS4',
  'device': device,
  'appVersion': '0.1.16',
  'result': result,
  'operatingSystem': 'Android',
};

Future<http.Request?> _pump(
  WidgetTester tester,
  PreviewHost host,
  PlatformVariant platform,
  List<TestedGame> tested,
) async {
  tester.view.physicalSize = const Size(800, 3000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  http.Request? seen;
  final client = MockClient((request) async {
    seen = request;
    return http.Response(
      jsonEncode({
        'reports': [
          _report('r1', 'Bloodborne', 'CUSA03173', 'playable', 'Vivo X200'),
          _report('r2', 'Bloodborne', 'CUSA03173', 'not-playable', 'POCO F6'),
          _report(_mineId, 'Islets', 'CUSA52139', 'playable', 'Vivo X200'),
        ],
      }),
      200,
    );
  });
  await tester.pumpWidget(
    StringsScope(
      strings: Strings(const {'en': {}}, 'en'),
      child: ThemeScope(
        theme: themeCatalogue.first,
        child: AppServices(
          host: host,
          platform: platform,
          edition: Edition.free,
          community: CommunityApi(
            host: host,
            platform: platform,
            client: client,
          ),
          info: const HostInfo(appVersion: '0.1.16', locale: 'en'),
          child: MaterialApp(home: CompatibilityPage(tested: tested)),
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
  return seen;
}

void main() {
  test(
    'tested lists: Android catalogue with video samples, iPhone observations',
    () {
      final android = TestedGames.parseCatalogue(
        jsonEncode({
          'revision': 'abc123',
          'games': [
            {
              'title': 'Bloodborne',
              'platform': 'PS4',
              'image': 'assets/screenshots/bloodborne.jpg',
              'notes': '',
            },
          ],
        }),
        jsonEncode({
          'videos': [
            {'id': 'v1', 'device': 'Vivo / Snapdragon 8 Gen 5'},
          ],
          'samples': {
            'bloodborne.jpg': [
              {'video': 'v1', 'second': 45, 'fps': 51},
              {'video': 'v1', 'second': 103, 'fps': 36},
            ],
          },
        }),
      );
      expect(android.single.fps, [51, 36]);
      expect(android.single.detail, 'Vivo / Snapdragon 8 Gen 5');
      expect(
        android.single.imageUrl.toString(),
        'https://raw.githubusercontent.com/llayerlinux/lsx4/abc123/assets/screenshots/bloodborne.jpg',
      );
      final ios = TestedGames.parseObservations(
        jsonEncode([
          {
            'id': 'CUSA05667',
            'title': 'Rain World',
            'fps': 60.018,
            'build': '128.9101',
          },
        ]),
      );
      expect(ios.single.fps, [60]);
      expect(ios.single.detail, 'CUSA05667 · 128.9101');
    },
  );

  test('the bundled lists load for both platforms', () async {
    TestWidgetsFlutterBinding.ensureInitialized();
    expect(
      await TestedGames.load(rootBundle, PlatformVariant.android),
      hasLength(greaterThan(50)),
    );
    expect(
      await TestedGames.load(rootBundle, PlatformVariant.ios),
      hasLength(greaterThan(20)),
    );
  });

  testWidgets(
    'Android: its own reports, conflicts flagged, mine filter, tested list under Playable',
    (tester) async {
      final host = PreviewHost();
      await host.setPreference('community.receipts', {_mineId: 'a' * 64});
      final request = await _pump(tester, host, PlatformVariant.android, const [
        TestedGame(title: 'Owlboy', platform: 'PS4', fps: [60]),
      ]);
      expect(request!.url.queryParameters['os'], 'Android');
      expect(find.text('Android community reports'), findsOneWidget);
      expect(find.text('Bloodborne'), findsOneWidget);
      expect(
        find.textContaining('Possible conflicting results'),
        findsOneWidget,
      );
      expect(
        find.text('Your report · add screenshot or video'),
        findsOneWidget,
      );
      expect(find.text('Owlboy'), findsOneWidget);

      await tester.tap(find.text('Mine'));
      await tester.pumpAndSettle();
      expect(find.text('Bloodborne'), findsNothing);
      expect(find.text('Islets'), findsOneWidget);
      expect(find.text('Owlboy'), findsNothing);

      await tester.tap(find.text('Mine'));
      await tester.tap(find.text('Unplayable'));
      await tester.pumpAndSettle();
      expect(find.textContaining('POCO F6'), findsOneWidget);
      expect(find.text('Islets'), findsNothing);

      await tester.enterText(find.byType(TextField), 'zzz');
      await tester.pumpAndSettle();
      expect(find.text('No matching community reports.'), findsOneWidget);
    },
  );

  testWidgets(
    'iOS: the heading names iOS and the tested list is the iPhone observations',
    (tester) async {
      final request = await _pump(
        tester,
        PreviewHost(),
        PlatformVariant.ios,
        const [
          TestedGame(
            title: 'Rain World',
            platform: 'PS4',
            fps: [60],
            detail: 'CUSA05667 · 128.9101',
          ),
        ],
      );
      expect(request!.url.queryParameters['os'], 'iOS');
      expect(find.text('iOS community reports'), findsOneWidget);
      expect(
        find.text('Previous iPhone gameplay observations'),
        findsOneWidget,
      );
      expect(find.text('Rain World'), findsOneWidget);
    },
  );
}
