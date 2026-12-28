import 'dart:ui';

enum ParticleKind { glyph, petal, leaf }

class Lsx4Theme {
  const Lsx4Theme({
    required this.index,
    required this.labelKey,
    required this.fallbackLabel,
    required this.gradient,
    required this.accent,
    required this.glow,
    required this.foreground,
    this.particle = ParticleKind.glyph,
  });

  final int index;
  final String labelKey;
  final String fallbackLabel;

  final List<Color> gradient;
  final Color accent;
  final Color glow;

  final Color foreground;
  final ParticleKind particle;

  bool get isLight => gradient[1].computeLuminance() > 0.4;

  ParticleKind particleAt(int index) =>
      particle == ParticleKind.glyph || index % 5 == 0
      ? ParticleKind.glyph
      : particle;

  double get fallSpeed => switch (particle) {
    ParticleKind.petal => 0.7,
    ParticleKind.leaf => 0.5,
    ParticleKind.glyph => 1.0,
  };
}

const List<Lsx4Theme> themeCatalogue = [
  Lsx4Theme(
    index: 0,
    labelKey: 'home_theme_playstation',
    fallbackLabel: 'Azure',
    gradient: [Color(0xff0f2448), Color(0xff0a1a35), Color(0xff03070f)],
    accent: Color(0xff6fb4ff),
    glow: Color(0xff6fb4ff),
    foreground: Color(0xffffffff),
  ),
  Lsx4Theme(
    index: 1,
    labelKey: 'home_theme_classic',
    fallbackLabel: 'Classic',
    gradient: [Color(0xff0f0f1a), Color(0xff0a0a14), Color(0xff050508)],
    accent: Color(0xff6abba0),
    glow: Color(0xff6abba0),
    foreground: Color(0xffffffff),
  ),
  Lsx4Theme(
    index: 2,
    labelKey: 'home_theme_sakura',
    fallbackLabel: 'Sakura',
    gradient: [Color(0xff35102a), Color(0xff1f0815), Color(0xff12050d)],
    accent: Color(0xffff91a4),
    glow: Color(0xffff6b8a),
    foreground: Color(0xffffffff),
    particle: ParticleKind.petal,
  ),
  Lsx4Theme(
    index: 3,
    labelKey: 'home_theme_autumn',
    fallbackLabel: 'Autumn',
    gradient: [Color(0xff2a1a0f), Color(0xff1a0f0a), Color(0xff0a0805)],
    accent: Color(0xffff8c00),
    glow: Color(0xffcd853f),
    foreground: Color(0xffffffff),
    particle: ParticleKind.leaf,
  ),
  Lsx4Theme(
    index: 4,
    labelKey: 'skin_classic98',
    fallbackLabel: 'Classic 98',
    gradient: [Color(0xff008080), Color(0xff71aaa6), Color(0xff006b6b)],
    accent: Color(0xffc0c0c0),
    glow: Color(0xff000080),
    foreground: Color(0xffffffff),
  ),
  Lsx4Theme(
    index: 5,
    labelKey: 'skin_terminal',
    fallbackLabel: 'Terminal',
    gradient: [Color(0xff07170f), Color(0xff040e08), Color(0xff020905)],
    accent: Color(0xff8af5a1),
    glow: Color(0xff75d98b),
    foreground: Color(0xffc2fbd0),
  ),
  Lsx4Theme(
    index: 6,
    labelKey: 'skin_orbital',
    fallbackLabel: 'Orbital',
    gradient: [Color(0xff122534), Color(0xff09151f), Color(0xff050e16)],
    accent: Color(0xffffbb69),
    glow: Color(0xff65bfd0),
    foreground: Color(0xffeef8ff),
  ),
  Lsx4Theme(
    index: 7,
    labelKey: 'skin_blueprint',
    fallbackLabel: 'Blueprint',
    gradient: [Color(0xff174e7e), Color(0xff103b65), Color(0xff092f51)],
    accent: Color(0xffacd9ff),
    glow: Color(0xff78b9f4),
    foreground: Color(0xffffffff),
  ),
  Lsx4Theme(
    index: 8,
    labelKey: 'skin_pocket',
    fallbackLabel: 'Pocket',
    gradient: [Color(0xff7d956b), Color(0xff91a980), Color(0xff728c62)],
    accent: Color(0xff264532),
    glow: Color(0xff43654a),
    foreground: Color(0xffd2dfb5),
  ),
  Lsx4Theme(
    index: 9,
    labelKey: 'skin_archive',
    fallbackLabel: 'Archive',
    gradient: [Color(0xffdfceb1), Color(0xffe9d9bb), Color(0xffcbb798)],
    accent: Color(0xff795135),
    glow: Color(0xff92704a),
    foreground: Color(0xff382b22),
  ),
  Lsx4Theme(
    index: 10,
    labelKey: 'skin_tokyo',
    fallbackLabel: 'Tokyo',
    gradient: [Color(0xff23102e), Color(0xff100d1f), Color(0xff090a16)],
    accent: Color(0xff65e6e9),
    glow: Color(0xfff48bd7),
    foreground: Color(0xffffeffc),
  ),
  Lsx4Theme(
    index: 11,
    labelKey: 'skin_ink',
    fallbackLabel: 'Ink',
    gradient: [Color(0xfff4f0e5), Color(0xfff4f0e5), Color(0xffe8e3d7)],
    accent: Color(0xff303030),
    glow: Color(0xff595959),
    foreground: Color(0xff161616),
  ),
  Lsx4Theme(
    index: 12,
    labelKey: 'skin_garden',
    fallbackLabel: 'Garden',
    gradient: [Color(0xffe1ead0), Color(0xffe8eed9), Color(0xffc8dab4)],
    accent: Color(0xff386246),
    glow: Color(0xff62824f),
    foreground: Color(0xff203c30),
    particle: ParticleKind.leaf,
  ),
  Lsx4Theme(
    index: 13,
    labelKey: 'skin_analog',
    fallbackLabel: 'Analog',
    gradient: [Color(0xff353536), Color(0xff222224), Color(0xff171719)],
    accent: Color(0xffffc57b),
    glow: Color(0xffe6a956),
    foreground: Color(0xfff6dfb3),
  ),
];
