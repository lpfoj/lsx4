import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:lsx4_ui/app_services.dart';
import 'package:lsx4_ui/community/api.dart';
import 'package:lsx4_ui/community/report_page.dart';
import 'package:lsx4_ui/core/edition.dart';
import 'package:lsx4_ui/core/platform_variant.dart';
import 'package:lsx4_ui/core/strings.dart';
import 'package:lsx4_ui/home/home_model.dart';
import 'package:lsx4_ui/host/preview_host.dart';
import 'package:lsx4_ui/theme/catalog.dart';
import 'package:lsx4_ui/theme/theme_scope.dart';

const _id = '1763600000000-0f0e0d0c-0b0a-4908-8706-050403020100';
final _token = 'a' * 64;

class _Server {
  final requests = <http.Request>[];
  final stored = <String, Map<String, Object?>>{};
  bool signedInAuthor = false;

  http.Response _report(Map<String, Object?> body, String id) {
    final report = {
      ...body,
      'id': id,
      if (signedInAuthor) 'author': {'id': 'u1', 'username': 'lsx'},
    };
    stored[id] = report;
    return http.Response(
      jsonEncode({'report': report, 'deleteToken': _token}),
      200,
    );
  }

  Future<http.Response> handle(http.Request request) async {
    requests.add(request);
    final path = request.url.path;
    if (request.method == 'POST' && path == '/api/community-reports') {
      return _report(jsonDecode(request.body) as Map<String, Object?>, _id);
    }
    if (path.startsWith('/api/community-reports/')) {
      final id = path.split('/').last;
      if (!stored.containsKey(id)) return http.Response('{}', 404);
      if (request.method == 'GET') {
        return http.Response(jsonEncode({'report': stored[id]}), 200);
      }
      if (request.method == 'PUT') {
        return _report(jsonDecode(request.body) as Map<String, Object?>, id);
      }
    }
    if (path == '/api/community-reports') {
      return http.Response(
        jsonEncode({'reports': stored.values.toList()}),
        200,
      );
    }
    return http.Response('{}', 404);
  }
}

ReportDraft _draft({
  String notes = 'Stable 30 FPS in the Cathedral Ward',
  String fps = '29.5',
}) => ReportDraft(
  gameTitle: 'Bloodborne',
  titleId: 'CUSA03173',
  platform: 'PS4',
  device: 'Vivo X200',
  osVersion: '15',
  appVersion: '0.1.16',
  result: ReportResult.playable,
  notes: notes,
  fps: fps,
  consent: true,
);

void main() {
  test(
    'payload: each app keeps its fields; invalid drafts never leave the device',
    () {
      final ios = _draft().payload(PlatformVariant.ios),
          android = _draft().payload(PlatformVariant.android);
      expect(ios['operatingSystem'], 'iOS');
      expect(ios['reportSource'], 'manual');
      expect(android.containsKey('operatingSystem'), isFalse);
      expect(android['androidVersion'], '15');
      expect(android['fps'], 29.5);
      expect(
        () => _draft(notes: 'short').payload(PlatformVariant.android),
        throwsA(isA<CommunityFailure>()),
      );
      expect(
        () => _draft(fps: '30.25').payload(PlatformVariant.android),
        throwsA(isA<CommunityFailure>()),
      );
      expect(ReportResult.offeredOn(PlatformVariant.ios), [
        ReportResult.playable,
        ReportResult.notPlayable,
      ]);
      expect(ReportResult.offeredOn(PlatformVariant.android), hasLength(4));
    },
  );

  test(
    'a second report of the same game updates the first one with its receipt',
    () async {
      final server = _Server();
      final host = PreviewHost();
      final api = CommunityApi(
        host: host,
        platform: PlatformVariant.android,
        client: MockClient(server.handle),
      );
      final book = ReceiptBook(host);

      await api.publish(_draft(), book);
      expect(await book.receipts(), {_id: _token});
      expect(await book.reportFor('CUSA03173'), _id);
      expect(
        server.requests.last.headers.containsKey('Authorization'),
        isFalse,
      );

      await api.publish(
        _draft(notes: 'Now 30 FPS everywhere after the update'),
        book,
      );
      final put = server.requests.last;
      expect(put.method, 'PUT');
      expect((jsonDecode(put.body) as Map)['deleteToken'], _token);
      expect(server.requests.where((r) => r.method == 'POST'), hasLength(1));

      server.stored.clear();
      await api.publish(_draft(), book);
      expect(server.requests.last.method, 'POST');
    },
  );

  test('signed in: the new report is sent with the account token', () async {
    final server = _Server()..signedInAuthor = true;
    final host = PreviewHost()
      ..session = {'token': 'session-token', 'id': 'u1'};
    final api = CommunityApi(
      host: host,
      platform: PlatformVariant.ios,
      client: MockClient(server.handle),
    );
    await api.publish(_draft(), ReceiptBook(host));
    final post = server.requests.firstWhere((r) => r.method == 'POST');
    expect(post.headers['Authorization'], 'Bearer session-token');
    expect(await ReceiptBook(host).receipts(), isEmpty);
  });

  testWidgets(
    'the form fills the device, waits for consent and marks the game after sending',
    (tester) async {
      tester.view.physicalSize = const Size(700, 2600);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final server = _Server();
      final host = PreviewHost();
      final model = HomeModel(
        host: host,
        platform: PlatformVariant.android,
        edition: Edition.free,
      );
      await model.start();
      final game = model.gameById('CUSA03173')!;
      await tester.pumpWidget(
        StringsScope(
          strings: Strings(const {'en': {}}, 'en'),
          child: ThemeScope(
            theme: themeCatalogue.first,
            child: AppServices(
              host: host,
              platform: PlatformVariant.android,
              edition: Edition.free,
              community: CommunityApi(
                host: host,
                platform: PlatformVariant.android,
                client: MockClient(server.handle),
              ),
              info: model.info,
              child: MaterialApp(
                home: ReportPage(model: model, game: game),
              ),
            ),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.widgetWithText(TextField, 'Preview Phone'), findsOneWidget);
      expect(find.text('GPU'), findsNothing);

      expect(find.text('Playable'), findsOneWidget);
      await tester.tap(find.byType(DropdownButton<ReportResult?>));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Low FPS').last);
      await tester.pumpAndSettle();
      await tester.enterText(
        find.widgetWithText(
          TextField,
          'Describe gameplay or the problem (10–1200 characters)',
        ),
        'Menus are fine, 18 FPS in the first area',
      );
      await tester.pump();
      FilledButton send() => tester.widget<FilledButton>(
        find.ancestor(
          of: find.text('Send public report'),
          matching: find.byWidgetPredicate((w) => w is FilledButton),
        ),
      );
      expect(send().onPressed, isNull);
      await tester.tap(find.byType(Switch));
      await tester.pump();
      expect(send().onPressed, isNotNull);

      await tester.tap(find.text('Send public report'));
      await tester.pumpAndSettle();
      expect(find.text('Report published'), findsOneWidget);
      expect(
        (jsonDecode(server.requests.last.body) as Map)['result'],
        'low-fps',
      );

      expect(model.gameById('CUSA03173')!.status, game.status);
    },
  );
}
