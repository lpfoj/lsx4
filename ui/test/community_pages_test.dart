import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:lsx4_ui/app.dart';
import 'package:lsx4_ui/app_services.dart';
import 'package:lsx4_ui/community/api.dart';
import 'package:lsx4_ui/community/pages.dart';
import 'package:lsx4_ui/core/edition.dart';
import 'package:lsx4_ui/core/platform_variant.dart';
import 'package:lsx4_ui/core/strings.dart';
import 'package:lsx4_ui/host/host_api.dart';
import 'package:lsx4_ui/host/preview_host.dart';
import 'package:lsx4_ui/theme/catalog.dart';
import 'package:lsx4_ui/theme/theme_scope.dart';

http.Response _json(Object body, [int status = 200]) => http.Response(
  jsonEncode(body),
  status,
  headers: {'content-type': 'application/json'},
);

const _strings = {
  'en': {
    'members_title': 'All users',
    'members_reports': r'Reports: %1$d',
    'thanks_title': 'Thanks',
    'thanks_android_note': 'Also in the Android version.',
    'thanks_ios_note': 'Also in the iOS version.',
    'community_old_version': '(old version)',
    'account_title': 'Account',
    'account_sign_in': 'Sign in',
    'account_sign_out': 'Sign out',
    'account_signed_in': 'You are signed in',
  },
};

MockClient _server({List<String>? calls}) => MockClient((request) async {
  final query = request.url.hasQuery ? '?${request.url.query}' : '';
  calls?.add('${request.method} ${request.url.path}$query');
  return switch (request.url.path) {
    '/api/users' => _json({
      'users': [
        {
          'id': 'u1',
          'username': 'lproj',
          'reportCount': 2,
          'clientPlatforms': ['android'],
        },
        {
          'id': 'u2',
          'username': 'Lutz',
          'supporter': true,
          'reportCount': 7,
          'clientPlatforms': ['ios'],
        },
      ],
    }),
    '/api/community-reports' => _json({
      'enabled': true,
      'reports': [
        {
          'id': 'r1',
          'gameTitle': 'Bloodborne',
          'titleId': 'CUSA03173',
          'platform': 'PS4',
          'device': 'iPhone 15 Pro',
          'appVersion': '128.9700',
          'result': 'not-playable',
          'operatingSystem': 'Android',
        },
        {
          'id': 'r2',
          'gameTitle': 'Islets',
          'titleId': 'CUSA52139',
          'platform': 'PS4',
          'device': 'iPhone 15 Pro',
          'appVersion': '128.9934',
          'result': 'playable',
          'fps': 59.6,
          'operatingSystem': 'Android',
        },
      ],
    }),
    '/api/supporters' => _json({
      'supporters': ['Lutz', 'Anna'],
      'supporterLinks': {
        'Lutz': 'https://ko-fi.com/lutz',
        'Anna': 'http://plain.example',
      },
    }),
    '/api/credits' => _json({
      'credits': [
        {
          'id': 'c1',
          'name': 'Retro Channel',
          'url': 'https://youtube.com/@retro',
          'descriptions': {'en': 'Setup videos'},
        },
      ],
    }),
    '/api/account/login' => _json({
      'token': 't0k',
      'user': {'id': 'u1', 'username': 'lproj'},
    }),
    '/api/account/me' => _json({
      'user': {'id': 'u1', 'username': 'lproj'},
    }),
    '/api/account/logout' => _json({}),
    _ => _json({'error': 'not found'}, 404),
  };
});

Widget _harness(
  Widget page, {
  required PreviewHost host,
  required CommunityApi community,
  PlatformVariant platform = PlatformVariant.android,
}) => StringsScope(
  strings: Strings(_strings, 'en'),
  child: ThemeScope(
    theme: themeCatalogue.first,
    child: AppServices(
      host: host,
      platform: platform,
      edition: Edition.free,
      community: community,
      info: const HostInfo(appVersion: '128.9934', locale: 'en'),
      child: MaterialApp(home: page),
    ),
  ),
);

void main() {
  testWidgets(
    'users: supporters first, search filters, a member shows their reports',
    (tester) async {
      final host = PreviewHost();
      final calls = <String>[];
      final community = CommunityApi(
        host: host,
        platform: PlatformVariant.android,
        client: _server(calls: calls),
      );
      await tester.pumpWidget(
        _harness(const UsersPage(), host: host, community: community),
      );
      await tester.pumpAndSettle();
      expect(find.text('All users'), findsOneWidget);
      expect(
        tester.getTopLeft(find.text('Lutz')).dy,
        lessThan(tester.getTopLeft(find.text('lproj')).dy),
      );
      expect(find.text('Reports: 7'), findsOneWidget);

      await tester.enterText(find.byType(TextField), 'lpr');
      await tester.pump();
      expect(find.text('Lutz'), findsNothing);

      await tester.tap(find.text('lproj'));
      await tester.pumpAndSettle();
      expect(calls.last, 'GET /api/community-reports?limit=24&user=u1');
      expect(find.text('Bloodborne'), findsOneWidget);
      expect(find.textContaining('(old version)'), findsOneWidget);
      expect(find.text('60 FPS'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'Thanks: only safe links open, iOS points to the Android version',
    (tester) async {
      final host = PreviewHost();
      final community = CommunityApi(
        host: host,
        platform: PlatformVariant.ios,
        client: _server(),
      );
      await tester.pumpWidget(
        _harness(
          const ThanksPage(),
          host: host,
          community: community,
          platform: PlatformVariant.ios,
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Also in the Android version.'), findsOneWidget);
      await tester.tap(find.text('Lutz'));
      await tester.tap(find.text('Anna'));
      expect(host.opened, ['https://ko-fi.com/lutz']);
    },
  );

  testWidgets('Bloggers: credits with descriptions in the UI language', (
    tester,
  ) async {
    final host = PreviewHost();
    final community = CommunityApi(
      host: host,
      platform: PlatformVariant.android,
      client: _server(),
    );
    await tester.pumpWidget(
      _harness(const BloggersPage(), host: host, community: community),
    );
    await tester.pumpAndSettle();
    expect(find.text('Setup videos'), findsOneWidget);
    await tester.tap(find.text('Retro Channel'));
    expect(host.opened, ['https://youtube.com/@retro']);
  });

  testWidgets(
    'account: sign in keeps the session in secure storage, sign out clears it',
    (tester) async {
      final host = PreviewHost();
      final community = CommunityApi(
        host: host,
        platform: PlatformVariant.android,
        client: _server(),
      );
      await tester.pumpWidget(
        _harness(const AccountPage(), host: host, community: community),
      );
      await tester.pumpAndSettle();
      await tester.enterText(find.byType(TextField).at(0), 'lproj');
      await tester.enterText(
        find.byType(TextField).at(1),
        'correct-horse-battery',
      );
      await tester.tap(find.text('Sign in'));
      await tester.pumpAndSettle();
      expect(find.text('You are signed in'), findsOneWidget);
      expect(host.session, {'token': 't0k', 'id': 'u1'});
      await tester.tap(find.text('Sign out'));
      await tester.pumpAndSettle();
      expect(host.session, isNull);
      expect(find.text('Sign in'), findsOneWidget);
    },
  );

  testWidgets(
    'the home Users section opens the shared page instead of a native screen',
    (tester) async {
      tester.view.physicalSize = const Size(390, 844);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final host = PreviewHost(games: const []);
      final community = CommunityApi(
        host: host,
        platform: PlatformVariant.android,
        client: _server(),
      );
      await tester.pumpWidget(
        Lsx4App(
          host: host,
          platform: PlatformVariant.android,
          strings: _strings,
          community: community,
        ),
      );
      await tester.pump();
      await tester.pump();
      await tester.scrollUntilVisible(
        find.text('All users'),
        200,
        scrollable: find.byType(Scrollable).first,
      );
      await tester.tap(find.text('All users'));
      await tester.pumpAndSettle();
      expect(host.opened, isEmpty);
      expect(find.byType(UsersPage), findsOneWidget);
      expect(find.text('Lutz'), findsOneWidget);
    },
  );
}
