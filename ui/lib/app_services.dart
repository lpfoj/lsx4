import 'package:flutter/widgets.dart';

import 'community/api.dart';
import 'core/edition.dart';
import 'core/platform_variant.dart';
import 'host/host_api.dart';

class AppServices extends InheritedWidget {
  const AppServices({
    super.key,
    required this.host,
    required this.platform,
    required this.edition,
    required this.community,
    required this.info,
    required super.child,
  });

  final HostApi host;
  final PlatformVariant platform;
  final Edition edition;
  final CommunityApi community;

  final HostInfo info;

  static AppServices of(BuildContext context) =>
      context.dependOnInheritedWidgetOfExactType<AppServices>()!;

  @override
  bool updateShouldNotify(AppServices oldWidget) =>
      host != oldWidget.host ||
      platform != oldWidget.platform ||
      edition != oldWidget.edition ||
      info != oldWidget.info;
}
