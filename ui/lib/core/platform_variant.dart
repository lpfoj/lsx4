import 'package:flutter/foundation.dart';

enum PlatformVariant {
  android,
  ios;

  static PlatformVariant get current {
    const forced = String.fromEnvironment('LSX4_PLATFORM');
    if (forced == 'ios') return ios;
    if (forced == 'android') return android;
    return defaultTargetPlatform == TargetPlatform.iOS ? ios : android;
  }

  PlatformGlyph get homeGlyph => switch (this) {
    android => PlatformGlyph.androidRobot,
    ios => PlatformGlyph.appleLogo,
  };

  bool get supportsDuo => this == ios;

  bool get usesSystemFont => this == ios;

  String get communityName => name;
}

enum PlatformGlyph { androidRobot, appleLogo }
