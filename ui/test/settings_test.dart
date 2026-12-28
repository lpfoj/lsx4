import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/testing.dart';
import 'package:http/http.dart' as http;
import 'package:lsx4_ui/app_services.dart';
import 'package:lsx4_ui/community/api.dart';
import 'package:lsx4_ui/core/edition.dart';
import 'package:lsx4_ui/core/platform_variant.dart';
import 'package:lsx4_ui/core/strings.dart';
import 'package:lsx4_ui/home/home_model.dart';
import 'package:lsx4_ui/host/host_api.dart';
import 'package:lsx4_ui/host/preview_host.dart';
import 'package:lsx4_ui/settings/catalogs.dart';
import 'package:lsx4_ui/settings/settings_pages.dart';
import 'package:lsx4_ui/theme/catalog.dart';
import 'package:lsx4_ui/theme/theme_scope.dart';

const _strings = {
  'en': {
    'category_graphics': 'Graphics',
    'graphics_gpu': 'GPU',
    'jit.setup.title': 'Set up JIT',
    'game_hidden_title': 'Hidden games',
    'optimization_tiered_jit': 'Tiered JIT',
    'optimization_arm_gpu_fast_path': 'ARM GPU fast path',
    'optimization_jit_trace_compilation': 'JIT trace compilation',
    'optimization_android_performance_hint': 'Android performance hints (ADPF)',
    'optimization_anisotropy_mode': 'Texture filtering',
    'managed_ios_unavailable': 'Android only',
    'managed_inherited': 'Use global setting',
    'managed_custom_value': 'Custom',
    'patches_catalogue': 'Catalogue',
    'patches_reset': 'Restore defaults',
  },
};

Widget _harness(
  Widget page, {
  required PreviewHost host,
  PlatformVariant platform = PlatformVariant.android,
  Set<String> capabilities = const {},
}) => StringsScope(
  strings: Strings(_strings, 'en'),
  child: ThemeScope(
    theme: themeCatalogue.first,
    child: AppServices(
      host: host,
      platform: platform,
      edition: Edition.free,
      community: CommunityApi(
        host: host,
        platform: platform,
        client: MockClient((_) async => http.Response('{}', 404)),
      ),
      info: HostInfo(
        appVersion: '128.9934',
        locale: 'en',
        capabilities: capabilities,
      ),
      child: MaterialApp(home: page),
    ),
  ),
);

Future<void> _tall(WidgetTester tester) async {
  tester.view.physicalSize = const Size(600, 4000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

void main() {
  test('the managed catalogue lists FSR and RCAS only on iOS and links trace to tiered JIT', () async {
    TestWidgetsFlutterBinding.ensureInitialized();
    final catalogue = await ManagedCatalogue.load(rootBundle);
    final fsr = catalogue.options.firstWhere((o) => o.key == 'managed_fsr');
    expect(fsr.listedOnPlatform(PlatformVariant.android), isFalse);
    expect(fsr.listedOnPlatform(PlatformVariant.ios), isTrue);
    final trace = catalogue.options.firstWhere(
      (o) => o.key == 'managed_jit_trace_compilation',
    );
    final tiered = catalogue.options.firstWhere(
      (o) => o.key == 'managed_tiered_jit',
    );
    expect(managedChange(catalogue.options, trace, true), {
      'managed_tiered_jit': true,
      'managed_jit_trace_compilation': true,
    });
    expect(managedChange(catalogue.options, tiered, false), {
      'managed_jit_trace_compilation': false,
      'managed_tiered_jit': false,
    });
  });

  test('turning a patch on switches off its group', () async {
    TestWidgetsFlutterBinding.ensureInitialized();
    final catalogue = await PatchCatalogue.load(rootBundle);
    final bloodborne = catalogue.forTitle('CUSA03173')!;
    final patches = bloodborne.list('android', PlatformVariant.android);
    final lod1 = patches.firstWhere(
      (p) => p.id == 'bloodborne_0109_model_lod_1',
    );
    final change = patchChange(patches, lod1, true);
    expect(change, containsPair('bloodborne_0109_model_lod_2', false));
    expect(change, containsPair('bloodborne_0109_model_lod_minus_2', false));
    expect(change, containsPair('bloodborne_0109_model_lod_1', true));

    expect(change, containsPair('bloodborne_0109_performance_patch', false));
    expect(bloodborne.list('community', PlatformVariant.android), isEmpty);
    expect(bloodborne.list('community', PlatformVariant.ios), isNotEmpty);
  });

  testWidgets(
    'settings root: platform entries follow host capabilities, native pages open through the host',
    (tester) async {
      await _tall(tester);
      final host = PreviewHost();
      final model = HomeModel(
        host: host,
        platform: PlatformVariant.android,
        edition: Edition.free,
      );
      await tester.pumpWidget(
        _harness(
          SettingsPage(model: model),
          host: host,
          capabilities: {'vulkanDrivers'},
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('GPU'), findsOneWidget);
      expect(find.text('Set up JIT'), findsNothing);
      expect(find.text('Hidden games'), findsNothing);
      await tester.tap(find.text('Graphics'));
      expect(host.opened, ['settings:graphics']);

      await tester.pumpWidget(
        _harness(
          SettingsPage(model: model),
          host: host,
          platform: PlatformVariant.ios,
          capabilities: {'jitSetup', 'settings.hiddenGames'},
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('GPU'), findsNothing);
      expect(find.text('Set up JIT'), findsOneWidget);
      expect(find.text('Hidden games'), findsOneWidget);
    },
  );

  testWidgets(
    'language page stores the choice; Android offers Brazilian Portuguese too (D-28)',
    (tester) async {
      await _tall(tester);
      final host = PreviewHost();
      final model = HomeModel(
        host: host,
        platform: PlatformVariant.android,
        edition: Edition.free,
      );
      await tester.pumpWidget(_harness(LanguagePage(model: model), host: host));
      await tester.pumpAndSettle();
      expect(find.textContaining('Português'), findsOneWidget);
      await tester.tap(find.textContaining('Русский'));
      await tester.pump();
      expect((await host.preferences(['ui.language']))['ui.language'], 'ru');
      expect(model.language, 'ru');
    },
  );

  testWidgets(
    'managed optimizations: dependencies, unavailable entries and the legacy anisotropy key',
    (tester) async {
      await _tall(tester);
      final host = PreviewHost();
      await host.setSettings('global', {'managed_limit_anisotropy_2x': true});
      final catalogue = await tester.runAsync(
        () => ManagedCatalogue.load(rootBundle),
      );
      await tester.pumpWidget(
        _harness(
          ManagedOptimizationsPage(catalogue: catalogue),
          host: host,
          platform: PlatformVariant.ios,
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Android only'), findsWidgets);
      expect(find.text('2×'), findsOneWidget);

      await tester.tap(find.text('JIT trace compilation'));
      await tester.pumpAndSettle();
      expect(host.stored['global'], containsPair('managed_tiered_jit', true));
      expect(
        host.stored['global'],
        containsPair('managed_jit_trace_compilation', true),
      );

      await tester.tap(find.text('Tiered JIT'));
      await tester.pumpAndSettle();
      expect(
        host.stored['global'],
        containsPair('managed_jit_trace_compilation', false),
      );

      await tester.tap(find.text('2×'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('1×').last);
      await tester.pumpAndSettle();
      expect(host.stored['global'], containsPair('managed_anisotropy_mode', 1));
      expect(
        host.stored['global']!.containsKey('managed_limit_anisotropy_2x'),
        isFalse,
      );
    },
  );

  testWidgets('managed optimizations per game keep sparse overrides', (
    tester,
  ) async {
    await _tall(tester);
    final host = PreviewHost();
    await host.setSettings('global', {'managed_tiered_jit': true});
    final catalogue = await tester.runAsync(
      () => ManagedCatalogue.load(rootBundle),
    );

    final presets = await tester.runAsync(() => TitlePresets.load(rootBundle));
    await tester.pumpWidget(
      _harness(
        ManagedOptimizationsPage(
          titleId: 'cusa03173',
          gameTitle: 'Bloodborne',
          catalogue: catalogue,
          presets: presets,
        ),
        host: host,
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Custom'), findsNothing);
    final tiered = tester.widget<SwitchListTile>(
      find.widgetWithText(SwitchListTile, 'Tiered JIT'),
    );
    expect(tiered.value, isTrue);
    await tester.tap(find.text('Tiered JIT'));
    await tester.pumpAndSettle();
    expect(host.stored['game:CUSA03173'], {
      'managed_tiered_jit': false,
      'managed_jit_trace_compilation': false,
    });
    expect(host.stored['global'], {'managed_tiered_jit': true});
    expect(find.text('Custom'), findsNWidgets(2));
  });

  testWidgets(
    'a game page starts from its title preset, not the global value',
    (tester) async {
      await _tall(tester);
      final host = PreviewHost();
      await host.setSettings('global', {'managed_arm_gpu_fast_path': true});
      final catalogue = await tester.runAsync(
        () => ManagedCatalogue.load(rootBundle),
      );
      final presets = await tester.runAsync(
        () => TitlePresets.load(rootBundle),
      );
      expect(
        presets!.forTitle('cusa01715', PlatformVariant.ios),
        containsPair('managed_readback_batching', false),
      );
      expect(presets.forTitle('CUSA01715', PlatformVariant.android), isEmpty);
      await tester.pumpWidget(
        _harness(
          ManagedOptimizationsPage(
            titleId: 'CUSA00556',
            gameTitle: 'The Last of Us',
            catalogue: catalogue,
            presets: presets,
          ),
          host: host,
          platform: PlatformVariant.ios,
        ),
      );
      await tester.pumpAndSettle();
      expect(
        tester
            .widget<SwitchListTile>(
              find.widgetWithText(SwitchListTile, 'ARM GPU fast path'),
            )
            .value,
        isFalse,
      );
    },
  );

  testWidgets(
    'patches: Android has no community catalogue, iOS can switch to it',
    (tester) async {
      await _tall(tester);
      final host = PreviewHost()..patchesCanDisable = false;
      final catalogue = await tester.runAsync(
        () => PatchCatalogue.load(rootBundle),
      );
      final bloodborne = catalogue!.forTitle('CUSA03173')!;
      await tester.pumpWidget(
        _harness(PatchGamePage(game: bloodborne), host: host),
      );
      await tester.pumpAndSettle();
      expect(find.text('Catalogue'), findsNothing);
      await tester.tap(find.text('Model LOD 1 (Lower)'));
      await tester.pumpAndSettle();
      expect(
        host.patches['CUSA00207']!.checked,
        containsPair('bloodborne_0109_model_lod_2', false),
      );
      expect(
        host.patches['CUSA00207']!.checked,
        containsPair('bloodborne_0109_model_lod_1', true),
      );
      await tester.tap(find.text('Restore defaults'));
      await tester.pumpAndSettle();
      expect(host.patches['CUSA00207']!.checked, isEmpty);

      await tester.pumpWidget(
        _harness(
          PatchGamePage(game: bloodborne),
          host: PreviewHost(),
          platform: PlatformVariant.ios,
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('Catalogue'), findsOneWidget);
    },
  );
}
