import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:lsx4_ui/app_services.dart';
import 'package:lsx4_ui/community/api.dart';
import 'package:lsx4_ui/core/edition.dart';
import 'package:lsx4_ui/core/platform_variant.dart';
import 'package:lsx4_ui/core/strings.dart';
import 'package:lsx4_ui/game/game_page.dart';
import 'package:lsx4_ui/home/home_model.dart';
import 'package:lsx4_ui/host/host_api.dart';
import 'package:lsx4_ui/host/preview_host.dart';
import 'package:lsx4_ui/settings/catalogs.dart';
import 'package:lsx4_ui/theme/catalog.dart';
import 'package:lsx4_ui/theme/theme_scope.dart';

const _strings = {
  'en': {
    'category_managed_optimizations': 'Managed optimizations',
    'patches_title': 'Game patches',
    'report_game_settings': 'Game settings',
    'game_status_supported': 'Playable',
    'game_status_unclassified': 'Unclassified',
    'game_remove_confirm': 'Remove',
  },
};

Future<(HomeModel, PreviewHost)> _pump(
  WidgetTester tester,
  String gameId, {
  Set<String> capabilities = const {},
}) async {
  tester.view.physicalSize = const Size(600, 2400);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  final host = PreviewHost(capabilities: capabilities);
  final model = HomeModel(
    host: host,
    platform: PlatformVariant.android,
    edition: Edition.free,
  );
  await model.start();
  final patches = await tester.runAsync(() => PatchCatalogue.load(rootBundle));
  await tester.pumpWidget(
    StringsScope(
      strings: Strings(_strings, 'en'),
      child: ThemeScope(
        theme: themeCatalogue.first,
        child: AppServices(
          host: host,
          platform: PlatformVariant.android,
          edition: Edition.free,
          community: CommunityApi(
            host: host,
            platform: PlatformVariant.android,
            client: MockClient((_) async => http.Response('', 404)),
          ),
          info: model.info,
          child: MaterialApp(
            home: GamePage(model: model, gameId: gameId, patches: patches),
          ),
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
  return (model, host);
}

void main() {
  testWidgets(
    'PS4 card: shared per-game pages, status starts the report, notes are kept',
    (tester) async {
      final (model, host) = await _pump(
        tester,
        'CUSA03173',
        capabilities: {'game.nativeSettings'},
      );
      expect(find.text('Managed optimizations'), findsOneWidget);
      expect(find.text('Game patches'), findsOneWidget);
      expect(find.text('Game settings'), findsOneWidget);
      expect(find.text('30.2'), findsOneWidget);

      await tester.enterText(find.byType(TextField), 'Stable at 30 in Yharnam');
      expect(
        (await host.preferences([GamePage.notesKey('CUSA03173')]))
            .values
            .single,
        'Stable at 30 in Yharnam',
      );

      await tester.tap(find.text('Playable').last);
      await tester.pumpAndSettle();
      await tester.tap(find.text('Unclassified').last);
      await tester.pumpAndSettle();
      expect(model.gameById('CUSA03173')!.status, ReportStatus.unknown);
      expect(host.opened, isEmpty);

      await tester.tap(find.text('Remove'));
      expect(host.opened, ['remove:CUSA03173']);
    },
  );

  testWidgets('PS5 card leaves its settings to the native PS5 page', (
    tester,
  ) async {
    await _pump(tester, 'PPSA28997', capabilities: {'game.ps5Settings'});
    expect(find.text('Managed optimizations'), findsNothing);
    expect(find.text('Game patches'), findsNothing);
    await tester.tap(find.text('Game settings'));
    final host =
        AppServices.of(tester.element(find.byType(GamePage))).host
            as PreviewHost;
    expect(host.opened, ['gameSettings:PPSA28997']);
  });
}
