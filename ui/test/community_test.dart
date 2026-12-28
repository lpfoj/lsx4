import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:lsx4_ui/community/api.dart';
import 'package:lsx4_ui/community/models.dart';
import 'package:lsx4_ui/core/platform_variant.dart';
import 'package:lsx4_ui/host/preview_host.dart';

http.Response _json(Object body, [int status = 200]) => http.Response(
  jsonEncode(body),
  status,
  headers: {'content-type': 'application/json'},
);

void main() {
  test(
    'users follow cursors, drop duplicates and send the site origin',
    () async {
      final seenOrigins = <String?>[];
      final api = CommunityApi(
        host: PreviewHost(),
        platform: PlatformVariant.android,
        client: MockClient((request) async {
          seenOrigins.add(request.headers['Origin']);
          return request.url.queryParameters['cursor'] == null
              ? _json({
                  'users': [
                    {
                      'id': '1',
                      'username': 'lproj',
                      'clientPlatforms': ['android', 'ios'],
                    },
                  ],
                  'cursor': 'c1',
                })
              : _json({
                  'users': [
                    {'id': '1', 'username': 'lproj'},
                    {'id': '2', 'username': 'Lutz', 'clientPlatform': 'ios'},
                  ],
                });
        }),
      );
      final users = await api.users();
      expect([for (final u in users) u.username], ['lproj', 'Lutz']);
      expect(users.first.registrationSources, ['Android', 'iOS']);
      expect(users.last.registrationSources, ['iOS']);
      expect(seenOrigins, everyElement('https://lsx45.app'));
    },
  );

  test('a repeated cursor is reported instead of looping forever', () async {
    final api = CommunityApi(
      host: PreviewHost(),
      platform: PlatformVariant.ios,
      client: MockClient(
        (_) async => _json({'reports': [], 'cursor': 'same', 'enabled': true}),
      ),
    );
    expect(
      api.reports(),
      throwsA(
        isA<CommunityFailure>().having(
          (f) => f.messageKey,
          'key',
          'report_error_pages',
        ),
      ),
    );
  });

  test('reports of this platform ask for its operating system', () async {
    Uri? asked;
    final api = CommunityApi(
      host: PreviewHost(),
      platform: PlatformVariant.android,
      client: MockClient((request) async {
        asked = request.url;
        return _json({
          'reports': [
            {
              'id': 'r1',
              'gameTitle': 'Islets',
              'titleId': 'CUSA52139',
              'platform': 'PS4',
              'device': 'Vivo',
              'appVersion': '0.1.15',
              'result': 'playable',
              'operatingSystem': 'Android',
            },
          ],
          'enabled': true,
        });
      }),
    );
    final reports = await api.reports(result: 'playable');
    expect(asked!.queryParameters, {
      'limit': '24',
      'os': 'Android',
      'result': 'playable',
    });
    expect(reports.single.playable, isTrue);
  });

  test(
    'registration sends the platform and stores the session securely',
    () async {
      late Map<String, Object?> sent;
      final host = PreviewHost();
      final api = CommunityApi(
        host: host,
        platform: PlatformVariant.android,
        client: MockClient((request) async {
          sent = jsonDecode(request.body) as Map<String, Object?>;
          return _json({
            'token': 't0k',
            'user': {'id': '7', 'username': 'player_7'},
          });
        }),
      );
      final user = await api.signIn(
        'player_7',
        'long-enough-password',
        register: true,
      );
      expect(sent['clientPlatform'], 'android');
      expect(user.username, 'player_7');
      expect(host.session, {'token': 't0k', 'id': '7'});
    },
  );

  test('server errors map to the shared message keys', () async {
    final api = CommunityApi(
      host: PreviewHost(),
      platform: PlatformVariant.ios,
      client: MockClient((_) async => _json({'error': 'taken'}, 409)),
    );
    expect(
      api.signIn('player_7', 'long-enough-password', register: true),
      throwsA(
        isA<CommunityFailure>().having(
          (f) => f.messageKey,
          'key',
          'account_taken',
        ),
      ),
    );
    expect(
      CommunityApi.validCredentials('ab', 'long-enough-password'),
      isFalse,
    );
  });

  test('links, avatars and versions follow the shared safety rules', () {
    expect(safeLink('https://ko-fi.com/lsx'), isNotNull);
    expect(safeLink('http://example.com'), isNull);
    expect(safeLink('https://user:pw@example.com'), isNull);
    final api = CommunityApi(
      host: PreviewHost(),
      platform: PlatformVariant.ios,
      client: MockClient((_) async => _json({})),
    );
    expect(
      api
          .avatarUrl('/community-avatars/0123456789abcdef0123456789abcdef.jpg')
          .toString(),
      'https://lsx45.app/community-avatars/0123456789abcdef0123456789abcdef.jpg',
    );
    expect(api.avatarUrl('/etc/passwd'), isNull);
    expect(AppVersion.isOlder('128.9921', '128.9934'), isTrue);
    expect(AppVersion.isOlder('v0.1.15', '0.1.12'), isFalse);
    expect(AppVersion.isOlder('beta', '0.1.12'), isFalse);
  });
}
