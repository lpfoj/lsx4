import 'package:flutter/widgets.dart';

import 'catalog.dart';

class ThemeScope extends InheritedWidget {
  const ThemeScope({super.key, required this.theme, required super.child});

  final Lsx4Theme theme;

  static Lsx4Theme of(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<ThemeScope>()?.theme ??
      themeCatalogue.first;

  @override
  bool updateShouldNotify(ThemeScope oldWidget) =>
      theme.index != oldWidget.theme.index;
}
