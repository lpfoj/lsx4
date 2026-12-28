import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:lsx4_ui/app_services.dart';
import 'package:lsx4_ui/community/api.dart';
import 'package:lsx4_ui/core/edition.dart';
import 'package:lsx4_ui/core/platform_variant.dart';
import 'package:lsx4_ui/core/strings.dart';
import 'package:lsx4_ui/host/host_api.dart';
import 'package:lsx4_ui/host/preview_host.dart';
import 'package:lsx4_ui/settings/privacy_pages.dart';
import 'package:lsx4_ui/theme/catalog.dart';
import 'package:lsx4_ui/theme/theme_scope.dart';

Future<void> _pump(
  WidgetTester tester,
  PreviewHost host,
  PlatformVariant platform,
  Widget page,
) async {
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
            client: MockClient((_) async => http.Response('', 404)),
          ),
          info: HostInfo(
            appVersion: '1',
            locale: 'en',
            capabilities: host.capabilities,
          ),
          child: MaterialApp(home: page),
        ),
      ),
    ),
  );
  await tester.pumpAndSettle();
}

class _PendingConsentHost extends PreviewHost {
  _PendingConsentHost()
    : super(
        capabilities: const {
          'settings.sharing',
          'sharing.reports',
          'crashReporting',
          'crashReportingOptIn',
        },
      );
  final pending = Completer<Map<String, Object?>>();
  @override
  Future<Map<String, Object?>> preferences(Iterable<String> keys) =>
      pending.future;
}

void main() {
  testWidgets('iOS crash consent stays off until preferences arrive', (
    tester,
  ) async {
    final host = _PendingConsentHost();
    await _pump(tester, host, PlatformVariant.ios, const SharingPage());
    final tile = find.ancestor(
      of: find.text('Send crash reports'),
      matching: find.byType(SwitchListTile),
    );
    expect(tester.widget<SwitchListTile>(tile).value, isFalse);
    expect(
      find.textContaining('This build does not upload crash reports'),
      findsNothing,
    );
    host.pending.complete({SharingPage.crashReports: false});
    await tester.pumpAndSettle();
  });

  testWidgets('iOS crash consent changes only when the user toggles it', (
    tester,
  ) async {
    final host = PreviewHost(
      capabilities: const {
        'settings.sharing',
        'sharing.reports',
        'crashReporting',
        'crashReportingOptIn',
      },
    );
    await host.setPreference(SharingPage.crashReports, false);
    await _pump(tester, host, PlatformVariant.ios, const SharingPage());
    await tester.tap(find.text('Send crash reports'));
    await tester.pump();
    expect(
      (await host.preferences([
        SharingPage.crashReports,
      ]))[SharingPage.crashReports],
      isTrue,
    );
    await tester.tap(find.text('Send crash reports'));
    await tester.pump();
    expect(
      (await host.preferences([
        SharingPage.crashReports,
      ]))[SharingPage.crashReports],
      isFalse,
    );
  });

  testWidgets('iOS: the report sharing switch, no crash reporting', (
    tester,
  ) async {
    final host = PreviewHost(
      capabilities: const {'settings.sharing', 'sharing.reports'},
    );
    await _pump(tester, host, PlatformVariant.ios, const SharingPage());
    expect(find.text('Send data to server'), findsOneWidget);
    expect(
      find.text('Send error reports to Firebase Crashlytics'),
      findsNothing,
    );
    await tester.tap(find.text('Send Playable / Unplayable reports'));
    await tester.pump();
    expect(
      (await host.preferences([SharingPage.reports]))[SharingPage.reports],
      false,
    );
  });

  testWidgets('Android with Firebase: crash reports and the privacy policy', (
    tester,
  ) async {
    final host = PreviewHost(
      capabilities: const {'settings.sharing', 'crashReporting'},
    );
    await _pump(tester, host, PlatformVariant.android, const SharingPage());
    expect(find.text('Data sharing'), findsOneWidget);
    expect(find.text('Send Playable / Unplayable reports'), findsNothing);
    await tester.tap(find.text('Send error reports to Firebase Crashlytics'));
    await tester.pump();
    expect(
      (await host.preferences([
        SharingPage.crashReports,
      ]))[SharingPage.crashReports],
      false,
    );
    await tester.tap(find.text('Privacy policy'));
    expect(host.opened, ['https://lsx4.app/privacy/']);
  });

  testWidgets(
    'hidden games: empty state, Restore returns the game to the library',
    (tester) async {
      final host = PreviewHost(games: const []);
      await _pump(tester, host, PlatformVariant.ios, const HiddenGamesPage());
      expect(find.text('No hidden games'), findsOneWidget);

      host.hidden.add(const GameEntry(id: 'CUSA03173', title: 'Bloodborne'));
      await _pump(
        tester,
        host,
        PlatformVariant.ios,
        HiddenGamesPage(key: UniqueKey()),
      );
      expect(find.text('Bloodborne'), findsOneWidget);
      await tester.tap(find.text('Restore'));
      await tester.pumpAndSettle();
      expect(find.text('No hidden games'), findsOneWidget);
      expect((await host.games()).single.id, 'CUSA03173');
    },
  );
}
