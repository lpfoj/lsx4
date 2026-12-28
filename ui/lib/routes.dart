import 'package:flutter/material.dart';

import 'app_services.dart';
import 'community/compatibility.dart';
import 'community/pages.dart';
import 'community/report_page.dart';
import 'game/game_page.dart';
import 'home/home_model.dart';
import 'home/themes_page.dart';
import 'settings/privacy_pages.dart';
import 'settings/settings_pages.dart';

Widget? flutterPage(String route, HomeModel model) => switch (route) {
  'users' => const UsersPage(),
  'thanks' => const ThanksPage(),
  'bloggers' => const BloggersPage(),
  'account' => const AccountPage(),
  'settings' => SettingsPage(model: model),
  'patches' => const PatchesPage(),
  'managedOptimizations' => const ManagedOptimizationsPage(),
  'compatibility' => const CompatibilityPage(),
  'themes' => ThemesPage(model: model),
  'settings:sharing' => const SharingPage(),
  'settings:hidden' => const HiddenGamesPage(),
  _
      when route.startsWith('game:') &&
          model.gameById(route.substring(5)) != null =>
    GamePage(model: model, gameId: route.substring(5)),
  _
      when route.startsWith('report:') &&
          model.gameById(route.substring(7)) != null =>
    ReportPage(model: model, game: model.gameById(route.substring(7))!),
  _ => null,
};

Future<void> openRoute(
  BuildContext context,
  HomeModel model,
  String route,
) async {
  final page = flutterPage(route, model);
  if (page == null) return AppServices.of(context).host.openNative(route);
  await Navigator.of(context)
      .push(MaterialPageRoute<void>(builder: (_) => page));
}
