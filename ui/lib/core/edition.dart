import 'platform_variant.dart';

enum Edition {
  free,
  gold;

  static const Edition current =
      String.fromEnvironment('LSX4_EDITION') == 'gold'
      ? Edition.gold
      : Edition.free;

  static const int freeThemeCount = 4;

  bool get isGold => this == gold;

  int visibleThemeCount(int catalogueSize) =>
      isGold ? catalogueSize : catalogueSize.clamp(0, freeThemeCount);

  int availableTheme(int index, int catalogueSize) =>
      index >= 0 && index < visibleThemeCount(catalogueSize) ? index : 0;

  bool get showsWelcome => isGold;

  bool showsSupportItem(PlatformVariant platform) =>
      !isGold && platform == PlatformVariant.android;
}
