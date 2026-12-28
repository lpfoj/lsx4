import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lsx4_ui/app.dart';
import 'package:lsx4_ui/core/edition.dart';
import 'package:lsx4_ui/core/platform_variant.dart';
import 'package:lsx4_ui/home/home_model.dart';
import 'package:lsx4_ui/home/home_screen.dart';
import 'package:lsx4_ui/host/host_api.dart';
import 'package:lsx4_ui/host/preview_host.dart';

class RecoveryHost extends PreviewHost {
  bool failInfo = false;
  bool failGames = false;
  bool blockGames = false;
  final requests = <Completer<List<GameEntry>>>[];

  @override
  Future<HostInfo> info() async {
    if (failInfo) throw PlatformException(code: 'host-not-ready');
    return super.info();
  }

  @override
  Future<List<GameEntry>> games() {
    if (failGames) {
      return Future.error(PlatformException(code: 'scan-unavailable'));
    }
    if (!blockGames) return super.games();
    final request = Completer<List<GameEntry>>();
    requests.add(request);
    return request.future;
  }
}

HomeModel model(RecoveryHost host) => HomeModel(
  host: host,
  platform: PlatformVariant.android,
  edition: Edition.free,
);

void main() {
  test(
    'overlapping import notifications cannot restore a stale library',
    () async {
      final host = RecoveryHost();
      final home = model(host);
      await home.start();
      host.blockGames = true;
      final first = home.refresh();
      final second = home.refresh();
      await Future<void>.delayed(Duration.zero);
      expect(host.requests, hasLength(1));
      host.requests.first.complete(const [
        GameEntry(id: 'CUSA00001', title: 'Before import'),
      ]);
      await Future<void>.delayed(Duration.zero);
      expect(host.requests, hasLength(2));
      host.requests.last.complete(const [
        GameEntry(id: 'CUSA00002', title: 'Newly imported game'),
      ]);
      await Future.wait([first, second]);
      expect(home.visibleGames.single.title, 'Newly imported game');
      home.dispose();
    },
  );

  test(
    'a failed scan keeps the library and a later refresh recovers',
    () async {
      final host = RecoveryHost();
      final home = model(host);
      await home.start();
      final original = home.visibleGames.map((game) => game.id).toList();
      host.failGames = true;
      await expectLater(home.refresh(), completes);
      expect(home.loadFailed, isTrue);
      expect(home.visibleGames.map((game) => game.id), original);
      host.failGames = false;
      await home.refresh();
      expect(home.loadFailed, isFalse);
      home.dispose();
    },
  );

  test('finishing a scan after leaving the launcher does not notify a disposed model', () async {
    final host = RecoveryHost();
    final home = model(host);
    await home.start();
    host.blockGames = true;
    final scan = home.refresh();
    await Future<void>.delayed(Duration.zero);
    home.dispose();
    host.requests.single.complete(const []);
    await expectLater(scan, completes);
  });

  test('startup host failure can be retried', () async {
    final host = RecoveryHost()..failInfo = true;
    final home = model(host);
    await expectLater(home.start(), completes);
    expect(home.loadFailed, isTrue);
    host.failInfo = false;
    await home.start();
    expect(home.loadFailed, isFalse);
    expect(home.visibleGames, isNotEmpty);
    home.dispose();
  });

  for (final platform in PlatformVariant.values) {
    for (final size in [
      const Size(320, 568),
      const Size(640, 320),
      const Size(280, 600),
    ]) {
      testWidgets('$platform recovery at ${size.width} x ${size.height}', (
        tester,
      ) async {
        tester.view.physicalSize = size;
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        final host = RecoveryHost()..failGames = true;
        await tester.pumpWidget(
          Lsx4App(host: host, platform: platform, strings: const {'en': {}}),
        );
        await tester.pump();
        await tester.pump();
        expect(find.text('Try again'), findsOneWidget);
        expect(tester.takeException(), isNull);
        host.failGames = false;
        await tester.tap(find.text('Try again'));
        await tester.pump();
        await tester.pump();
        expect(find.text('Try again'), findsNothing);
        final recovered = tester
            .widget<HomeScreen>(find.byType(HomeScreen))
            .model;
        expect(
          recovered.visibleGames.any((game) => game.title == 'Bloodborne'),
          isTrue,
        );
        await tester.scrollUntilVisible(
          find.text('Bloodborne'),
          150,
          scrollable: find
              .descendant(
                of: find.byType(HomeScreen),
                matching: find.byType(Scrollable),
              )
              .last,
        );
        await tester.ensureVisible(find.text('Bloodborne'));
        await tester.pump(const Duration(milliseconds: 300));
        expect(find.text('Bloodborne').hitTestable(), findsOneWidget);
        expect(tester.takeException(), isNull);
        await tester.pumpWidget(const SizedBox());
      });
    }
  }
}
