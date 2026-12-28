import 'dart:ui';

abstract final class Glyphs {
  static final Path androidRobot = () {
    const s = 1 / 28;
    final path = Path()
      ..moveTo(-8 * s, -3 * s)
      ..arcTo(
        Rect.fromLTRB(-8 * s, -11 * s, 8 * s, 5 * s),
        3.14159265,
        3.14159265,
        false,
      )
      ..lineTo(-8 * s, -3 * s)
      ..close();
    for (final r in const [
      [-8.0, -1.0, 8.0, 10.0],
      [-12.0, -1.0, -9.0, 9.0],
      [9.0, -1.0, 12.0, 9.0],
      [-6.0, 8.0, -2.0, 15.0],
      [2.0, 8.0, 6.0, 15.0],
    ]) {
      path.addRRect(
        RRect.fromLTRBR(
          r[0] * s,
          r[1] * s,
          r[2] * s,
          r[3] * s,
          const Radius.circular(1.5 * s),
        ),
      );
    }
    return path;
  }();

  static const List<(Offset, Offset)> androidAntennae = [
    (Offset(-5 / 28, -9 / 28), Offset(-8 / 28, -14 / 28)),
    (Offset(5 / 28, -9 / 28), Offset(8 / 28, -14 / 28)),
  ];

  static final Path petal = Path()
    ..moveTo(0, -1.8)
    ..quadraticBezierTo(1.4, -0.5, 0, 0.9)
    ..quadraticBezierTo(-1.4, -0.5, 0, -1.8)
    ..close();

  static final Path leaf = () {
    const points = [
      Offset(0, -1),
      Offset(0.25, -0.6),
      Offset(0.7, -0.5),
      Offset(0.4, -0.2),
      Offset(0.8, 0.1),
      Offset(0.3, 0.4),
      Offset(0.1, 0.7),
      Offset(0, 0.9),
      Offset(-0.1, 0.7),
      Offset(-0.3, 0.4),
      Offset(-0.8, 0.1),
      Offset(-0.4, -0.2),
      Offset(-0.7, -0.5),
      Offset(-0.25, -0.6),
    ];
    return Path()..addPolygon([for (final p in points) p * 1.8], true);
  }();
}
