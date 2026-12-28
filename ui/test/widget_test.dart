import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:lsx4_ui/app.dart';
import 'package:lsx4_ui/community/report_page.dart';
import 'package:lsx4_ui/core/edition.dart';
import 'package:lsx4_ui/core/platform_variant.dart';
import 'package:lsx4_ui/core/strings.dart';
import 'package:lsx4_ui/game/game_page.dart';
import 'package:lsx4_ui/home/home_model.dart';
import 'package:lsx4_ui/home/home_screen.dart';
import 'package:lsx4_ui/home/themes_page.dart';
import 'package:lsx4_ui/host/host_api.dart';
import 'package:lsx4_ui/host/preview_host.dart';
import 'package:lsx4_ui/routes.dart';
import 'package:lsx4_ui/theme/catalog.dart';

const _table = {
  'en': {
    'game_details_named': 'Details: {game}',
    'audio_ngs2_error_name': 'Choose %1\$s',
    'fps': '%.1f FPS',
  },
  'ru': {'game_details_named': 'Сведения: {game}'},
};

HomeModel _model({
  PlatformVariant platform = PlatformVariant.ios,
  Edition edition = Edition.free,
  PreviewHost? host,
}) => HomeModel(
  host: host ?? PreviewHost(),
  platform: platform,
  edition: edition,
);

void main() {
  group('Edition (D-40..D-43)', () {
    test('free shows the four base themes, gold the whole catalogue', () {
      expect(Edition.free.visibleThemeCount(themeCatalogue.length), 4);
      expect(Edition.gold.visibleThemeCount(themeCatalogue.length), 14);
    });

    test(
      'a Gold theme saved in the free build falls back to the first theme',
      () {
        expect(Edition.free.availableTheme(9, 14), 0);
        expect(Edition.gold.availableTheme(9, 14), 9);
      },
    );

    test('support item only in the Android free build', () {
      expect(Edition.free.showsSupportItem(PlatformVariant.android), isTrue);
      expect(Edition.free.showsSupportItem(PlatformVariant.ios), isFalse);
      expect(Edition.gold.showsSupportItem(PlatformVariant.android), isFalse);
    });
  });

  group('PlatformVariant (D-01)', () {
    test('home glyph differs per platform', () {
      expect(PlatformVariant.android.homeGlyph, PlatformGlyph.androidRobot);
      expect(PlatformVariant.ios.homeGlyph, PlatformGlyph.appleLogo);
    });

    test('petal and leaf themes mix in one platform glyph out of five', () {
      final sakura = themeCatalogue[2];
      expect(sakura.particleAt(0), ParticleKind.glyph);
      expect(sakura.particleAt(1), ParticleKind.petal);
      expect(themeCatalogue[0].particleAt(1), ParticleKind.glyph);
    });
  });

  group('Strings', () {
    test('fills iOS and Android placeholders and falls back to English', () {
      final ru = Strings(_table, 'ru');
      expect(
        ru.format('game_details_named', '', named: {'game': 'Bloodborne'}),
        'Сведения: Bloodborne',
      );
      expect(
        ru.format('audio_ngs2_error_name', '', args: ['libSceNgs2.sprx']),
        'Choose libSceNgs2.sprx',
      );
      expect(
        Strings(_table, 'en').format('fps', '', args: [29.94]),
        '29.9 FPS',
      );
      expect(Strings.resolve('pt-BR'), 'pt-BR');
      expect(Strings.resolve('ru-RU'), 'ru');
      expect(Strings.resolve('ja'), 'en');
    });
  });

  group('HomeModel', () {
    test(
      'sections first, then PS5, then PS4 games; support item on Android free',
      () async {
        final model = _model(platform: PlatformVariant.android);
        await model.start();
        final ids = [for (final item in model.entries) item.id];
        expect(ids.first, 'support');
        expect(ids.sublist(1, 6), [
          for (final s in HomeSection.values) 'menu:${s.name}',
        ]);
        expect(ids[6], 'PPSA28997');
        expect(ids.skip(7), everyElement(startsWith('CUSA')));
      },
    );

    test('search hides sections and filters by title or id', () async {
      final model = _model();
      await model.start();
      model.setSearch('blood');
      expect([for (final item in model.entries) item.id], ['CUSA03173']);
      model.setSearch('ppsa');
      expect([for (final item in model.entries) item.id], ['PPSA28997']);
    });

    test('playable first counts recorded gameplay FPS as playable', () async {
      final model = _model();
      await model.start();
      model.setSort(LibrarySort.playableFirst);
      final order = [for (final g in model.visibleGames) g.id];
      expect(
        order.indexOf('CUSA25416'),
        greaterThan(order.indexOf('CUSA01715')),
      );
    });

    test('move to top persists a manual order', () async {
      final host = PreviewHost();
      final model = _model(host: host);
      await model.start();
      model.moveToTop('CUSA52139');
      expect(model.visibleGames.first.id, 'CUSA52139');
      expect(
        (await host.preferences([Prefs.manualOrder]))[Prefs.manualOrder],
        startsWith('CUSA52139,'),
      );
    });

    test('import menu lists only what the host offers (D-11)', () async {
      final model = _model(
        host: PreviewHost(capabilities: {'import.folder', 'import.local'}),
      );
      await model.start();
      expect(model.importOptions, [ImportOption.folder, ImportOption.local]);
      expect(model.importOptions.first.route, 'import:folder');
    });

    test('stored layout indexes match iOS GoldLayout; unknown values show the list', () {
      expect(HomeLayout.fromIndex(7), HomeLayout.cinematic);
      expect(HomeLayout.fromIndex(5), HomeLayout.tilesHorizontal);
      expect(HomeLayout.fromIndex(99), HomeLayout.list);
      expect(HomeLayout.fromIndex('x'), HomeLayout.list);
    });
  });

  for (final layout in HomeLayout.values) {
    testWidgets('layout ${layout.name} renders in phone and tablet sizes', (
      tester,
    ) async {
      for (final size in const [
        Size(390, 844),
        Size(844, 390),
        Size(1180, 820),
      ]) {
        tester.view.physicalSize = size;
        tester.view.devicePixelRatio = 1;
        final host = PreviewHost();
        await host.setPreference(Prefs.layout, layout.index);
        await tester.pumpWidget(
          Lsx4App(
            host: host,
            platform: PlatformVariant.android,
            strings: _table,
          ),
        );
        await tester.pump();
        await tester.pump();
        expect(tester.takeException(), isNull);
        expect(find.text('LSX4'), findsWidgets);
        await tester.pumpWidget(const SizedBox());
      }
      tester.view.reset();
    });
  }

  testWidgets('home lists games and launches on tap', (tester) async {
    final host = PreviewHost(
      games: const [GameEntry(id: 'CUSA03173', title: 'Bloodborne')],
    );
    await tester.pumpWidget(
      Lsx4App(host: host, platform: PlatformVariant.ios, strings: _table),
    );
    await tester.pump();
    await tester.pump();
    expect(find.text('LSX4'), findsOneWidget);
    expect(find.text('Bloodborne'), findsOneWidget);
    await tester.tap(find.text('Bloodborne'));
    expect(host.launched, ['CUSA03173']);
    await tester.longPress(find.text('Bloodborne'));
    await tester.pumpAndSettle();
    expect(host.opened, isEmpty);
    expect(find.byType(GamePage), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'holding a game marks it: 4 s Unplayable, 5 s Playable, shorter opens details',
    (tester) async {
      final host = PreviewHost(
        games: const [
          GameEntry(id: 'CUSA03173', title: 'Bloodborne'),
          GameEntry(id: 'CUSA52139', title: 'Islets'),
        ],
        capabilities: const {'markGame.nativeReport'},
      );
      await tester.pumpWidget(
        Lsx4App(host: host, platform: PlatformVariant.android, strings: _table),
      );
      await tester.pump();
      await tester.pump();
      Future<void> hold(String title, Duration duration) async {
        final gesture = await tester.startGesture(
          tester.getCenter(find.text(title)),
        );
        await tester.pump(duration);
        await gesture.up();
        await tester.pump();
      }

      await hold('Bloodborne', const Duration(milliseconds: 5300));
      await hold('Islets', const Duration(milliseconds: 4300));
      await hold('Islets', const Duration(milliseconds: 1500));
      expect(host.marks, {'CUSA03173': true, 'CUSA52139': false});
      await tester.pumpAndSettle();
      expect(find.byType(GamePage), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'a native overlay leaves only the backdrop; closing it brings the home back',
    (tester) async {
      final host = PreviewHost();
      await tester.pumpWidget(
        Lsx4App(host: host, platform: PlatformVariant.android, strings: _table),
      );
      await tester.pump();
      await tester.pump();
      expect(find.text('Bloodborne').hitTestable(), findsOneWidget);
      host.emit(const NativeOverlay(true));
      await tester.pump();
      expect(find.text('Bloodborne').hitTestable(), findsNothing);
      host.emit(const NativeOverlay(false));
      await tester.pump();
      expect(find.text('Bloodborne').hitTestable(), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'import progress and its result show on the home; the library scan does not',
    (tester) async {
      final host = PreviewHost();
      await tester.pumpWidget(
        Lsx4App(host: host, platform: PlatformVariant.android, strings: _table),
      );
      await tester.pump();
      await tester.pump();
      host.emit(const HostStatus('scan', 'Scanning the library', true));
      await tester.pump();
      expect(find.byKey(const ValueKey('work-status')), findsNothing);
      host.emit(const HostStatus('import', 'Copying 1.2 of 31.5 GB', true));
      await tester.pump();
      expect(find.text('Copying 1.2 of 31.5 GB'), findsOneWidget);
      expect(
        find.descendant(
          of: find.byKey(const ValueKey('work-status')),
          matching: find.byType(CircularProgressIndicator),
        ),
        findsOneWidget,
      );
      host.emit(
        const HostStatus('import', 'Not enough storage for the game', false),
      );
      await tester.pump();
      expect(find.text('Not enough storage for the game'), findsOneWidget);
      expect(
        find.descendant(
          of: find.byKey(const ValueKey('work-status')),
          matching: find.byType(CircularProgressIndicator),
        ),
        findsNothing,
      );
      await tester.pump(
        HomeModel.workResultTime + const Duration(milliseconds: 100),
      );
      expect(find.byKey(const ValueKey('work-status')), findsNothing);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'Android: a mark opens the shared report form with the result chosen',
    (tester) async {
      final host = PreviewHost(
        games: const [GameEntry(id: 'CUSA03173', title: 'Bloodborne')],
      );
      await tester.pumpWidget(
        Lsx4App(host: host, platform: PlatformVariant.android, strings: _table),
      );
      await tester.pump();
      await tester.pump();
      final gesture = await tester.startGesture(
        tester.getCenter(find.text('Bloodborne')),
      );
      await tester.pump(const Duration(milliseconds: 5300));
      await gesture.up();
      await tester.pumpAndSettle();
      expect(host.marks, {'CUSA03173': true});
      expect(find.byType(ReportPage), findsOneWidget);
      expect(find.text('Playable'), findsOneWidget);
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'themes: a tap previews, Apply keeps; the free edition lists the base themes',
    (tester) async {
      final host = PreviewHost(capabilities: const {'themes.visualEffects'});
      await tester.pumpWidget(
        Lsx4App(host: host, platform: PlatformVariant.android, strings: _table),
      );
      await tester.pump();
      await tester.pump();
      final model = HomeModel(
        host: host,
        platform: PlatformVariant.android,
        edition: Edition.free,
      );
      await model.start();
      final context = tester.element(find.byType(HomeScreen));
      unawaited(openRoute(context, model, 'themes'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
      expect(find.byType(ThemesPage), findsOneWidget);
      expect(find.text('Classic 98'), findsNothing);
      await tester.tap(find.text('Sakura'));
      await tester.pump();
      expect((await host.preferences(['ui.theme']))['ui.theme'], isNull);
      await tester.tap(find.text('Apply'));
      await tester.pump();
      expect((await host.preferences(['ui.theme']))['ui.theme'], 2);
      await tester.tap(find.text('Decorative effects'));
      await tester.pump();
      expect(
        (await host.preferences([
          ThemesPage.visualEffects,
        ]))[ThemesPage.visualEffects],
        false,
      );
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'themes: Apply stays above the system navigation bar, the grid starts under the header',
    (tester) async {
      tester.view.padding = const FakeViewPadding(top: 24, bottom: 48);
      tester.view.viewPadding = const FakeViewPadding(top: 24, bottom: 48);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      final host = PreviewHost();
      await tester.pumpWidget(
        Lsx4App(host: host, platform: PlatformVariant.android, strings: _table),
      );
      await tester.pump();
      await tester.pump();
      final model = HomeModel(
        host: host,
        platform: PlatformVariant.android,
        edition: Edition.free,
      );
      await model.start();
      unawaited(
        openRoute(tester.element(find.byType(HomeScreen)), model, 'themes'),
      );
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
      final screen =
          tester.view.physicalSize.height / tester.view.devicePixelRatio;
      expect(
        tester.getBottomLeft(find.text('Apply')).dy,
        lessThanOrEqualTo(screen - 48),
      );
      final firstTile = find
          .descendant(
            of: find.byType(GridView),
            matching: find.byType(GestureDetector),
          )
          .first;
      expect(
        tester.getTopLeft(firstTile).dy,
        tester.getTopLeft(find.byType(GridView)).dy,
      );
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets('list rows carry the platform badge once, next to the title ID', (
    tester,
  ) async {
    final host = PreviewHost(
      games: [const GameEntry(id: 'CUSA03173', title: 'Bloodborne')],
    );
    await tester.pumpWidget(
      Lsx4App(host: host, platform: PlatformVariant.android, strings: _table),
    );
    await tester.pump();
    await tester.pump();
    expect(find.text('Bloodborne'), findsOneWidget);
    expect(find.text('PS4'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets(
    'a tap launches an installed game and opens the card of one without files',
    (tester) async {
      final host = PreviewHost(
        games: [
          const GameEntry(id: 'CUSA03173', title: 'Bloodborne'),
          const GameEntry(
            id: 'CUSA00004',
            title: 'inFAMOUS Second Son',
            installed: false,
          ),
        ],
      );
      await tester.pumpWidget(
        Lsx4App(host: host, platform: PlatformVariant.android, strings: _table),
      );
      await tester.pump();
      await tester.pump();
      await tester.tap(find.text('Bloodborne'));
      await tester.pump(const Duration(milliseconds: 400));
      expect(host.launched, ['CUSA03173']);
      await tester.tap(find.text('inFAMOUS Second Son'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
      expect(find.byType(GamePage), findsOneWidget);
      expect(host.launched, ['CUSA03173']);
      expect(host.opened, isNot(contains('game:CUSA00004')));
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'support item: first in the free Android library, plain title, opens ko-fi',
    (tester) async {
      final host = PreviewHost(
        games: [const GameEntry(id: 'CUSA03173', title: 'Bloodborne')],
      );
      final model = HomeModel(
        host: host,
        platform: PlatformVariant.android,
        edition: Edition.free,
      );
      await model.start();
      expect(model.entries.first, isA<SupportItem>());
      await tester.pumpWidget(
        Lsx4App(host: host, platform: PlatformVariant.android, strings: _table),
      );
      await tester.pump();
      await tester.pump();
      expect(find.textContaining('Gold'), findsNothing);
      await tester.tap(find.text('Support the developer'));
      await tester.pump(const Duration(milliseconds: 400));
      expect(host.opened, contains(SupportItem.url));
      await tester.pumpWidget(const SizedBox());
    },
  );

  testWidgets(
    'Gold retro games: PS1 badge after PS4, status only, no report; import entries by capability',
    (tester) async {
      final host = PreviewHost(
        games: [
          const GameEntry(id: 'CUSA03173', title: 'Bloodborne'),
          GameEntry.fromMap(const {
            'id': 'ps1-crash',
            'title': 'Crash Bandicoot',
            'platform': 'ps1',
          }),
        ],
        capabilities: const {'import.ps1', 'import.psp', 'import.bios'},
      );
      final model = HomeModel(
        host: host,
        platform: PlatformVariant.android,
        edition: Edition.gold,
      );
      await model.start();
      final games = [
        for (final entry in model.entries)
          if (entry is GameItem) entry.game,
      ];
      expect([for (final game in games) game.platform.label], ['PS4', 'PS1']);
      expect(
        model.importOptions.map((o) => o.name),
        containsAll(['ps1', 'psp', 'bios']),
      );
      expect(
        await model.markGame(games.last, playable: true),
        isFalse,
        reason: 'no public report for PS1',
      );

      await tester.pumpWidget(
        Lsx4App(host: host, platform: PlatformVariant.android, strings: _table),
      );
      await tester.pump();
      await tester.pump();
      final context = tester.element(find.byType(HomeScreen));
      unawaited(openRoute(context, model, 'game:ps1-crash'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 400));
      expect(find.text('Managed optimizations'), findsNothing);
      expect(find.text('Report a game result'), findsNothing);
      await tester.pumpWidget(const SizedBox());
    },
  );
}
