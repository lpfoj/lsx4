import 'dart:math' as math;
import 'dart:ui' as ui;

import 'package:flutter/foundation.dart';
import 'package:flutter/scheduler.dart';
import 'package:flutter/widgets.dart';

import '../../core/platform_variant.dart';
import '../../theme/catalog.dart';
import 'glyphs.dart';

class HomeBackdrop extends StatefulWidget {
  const HomeBackdrop({
    super.key,
    required this.theme,
    required this.glyph,
    this.hostGlyph,
    this.animated = true,
  });

  final Lsx4Theme theme;
  final PlatformGlyph glyph;
  final ui.Image? hostGlyph;
  final bool animated;

  @override
  State<HomeBackdrop> createState() => _HomeBackdropState();
}

class _HomeBackdropState extends State<HomeBackdrop>
    with SingleTickerProviderStateMixin {
  static const _frameInterval = Duration(microseconds: 1000000 ~/ 24);

  late final Ticker _ticker = createTicker(_onTick);
  final ValueNotifier<double> _time = ValueNotifier(0);
  Duration _lastFrame = Duration.zero;

  void _onTick(Duration elapsed) {
    if (elapsed - _lastFrame < _frameInterval) return;
    _lastFrame = elapsed;
    _time.value = elapsed.inMicroseconds / 1e6;
  }

  void _syncTicker() {
    final run =
        widget.animated &&
        !MediaQuery.disableAnimationsOf(context) &&
        TickerMode.valuesOf(context).enabled;
    if (run && !_ticker.isActive) {
      _lastFrame = Duration.zero;
      _ticker.start();
    } else if (!run && _ticker.isActive) {
      _ticker.stop();
    }
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _syncTicker();
  }

  @override
  void didUpdateWidget(HomeBackdrop oldWidget) {
    super.didUpdateWidget(oldWidget);
    _syncTicker();
  }

  @override
  void dispose() {
    _ticker.dispose();
    _time.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => IgnorePointer(
    child: ExcludeSemantics(
      child: RepaintBoundary(
        child: CustomPaint(
          painter: BackdropPainter(
            theme: widget.theme,
            glyph: widget.glyph,
            hostGlyph: widget.hostGlyph,
            time: _time,
          ),
          size: Size.infinite,
        ),
      ),
    ),
  );
}

class BackdropPainter extends CustomPainter {
  BackdropPainter({
    required this.theme,
    required this.glyph,
    required this.time,
    this.hostGlyph,
  }) : super(repaint: time);

  static const particleCount = 48;

  final Lsx4Theme theme;
  final PlatformGlyph glyph;
  final ui.Image? hostGlyph;
  final ValueListenable<double> time;

  @override
  void paint(Canvas canvas, Size size) {
    final t = time.value;
    final bounds = Offset.zero & size;
    final accent = theme.accent;
    canvas.drawRect(
      bounds,
      Paint()
        ..shader = ui.Gradient.linear(
          Offset.zero,
          size.bottomRight(Offset.zero),
          theme.gradient,
          const [0, 0.5, 1],
        ),
    );

    const poolX = [0.12, 0.65, 0.94], poolY = [0.26, 0.78, 0.08];
    const poolAlpha = [0.23, 0.16, 0.10], poolRadius = [0.38, 0.32, 0.24];
    for (var i = 0; i < 3; i++) {
      final center = Offset(size.width * poolX[i], size.height * poolY[i]);
      canvas.drawRect(
        bounds,
        Paint()
          ..shader = ui.Gradient.radial(center, size.width * poolRadius[i], [
            accent.withValues(alpha: poolAlpha[i]),
            accent.withValues(alpha: 0),
          ]),
      );
    }

    for (var i = 0; i < 3; i++) {
      final baseline = size.height * (0.39 + i * 0.11);
      final wave = Path()
        ..moveTo(-20, baseline)
        ..cubicTo(
          size.width * 0.3,
          baseline + math.sin(t * 0.4 + i) * 75,
          size.width * 0.68,
          baseline - 85,
          size.width + 20,
          baseline + 50,
        );
      canvas.drawPath(
        wave,
        Paint()
          ..style = PaintingStyle.stroke
          ..strokeWidth = 2 + i * 9
          ..color = accent.withValues(alpha: 0.12 - i * 0.025),
      );
    }

    for (var i = 0; i < particleCount; i++) {
      final x = size.width * ((i * 37) % 97 / 97) + math.sin(t * 0.25 + i) * 18;
      final fall = t * (12 + i % 5 * 4) * theme.fallSpeed;
      final y =
          (size.height * ((i * 29) % 101 / 101) + fall) % (size.height + 40) -
          20;
      final radius = 3.0 + i % 5;
      final color = accent.withValues(alpha: 0.2 + (i % 3) * 0.08);
      canvas.save();
      canvas.translate(x, y);
      switch (theme.particleAt(i)) {
        case ParticleKind.glyph:
          canvas.rotate(math.sin(t * 0.2 + i) * 0.35);
          _drawGlyph(canvas, radius, color);
        case ParticleKind.petal:
          canvas.rotate(t * 0.15 + i);
          canvas.scale(radius);
          canvas.drawPath(Glyphs.petal, Paint()..color = color);
        case ParticleKind.leaf:
          canvas.rotate(t * 0.15 + i);
          canvas.scale(radius);
          canvas.drawPath(Glyphs.leaf, Paint()..color = color);
      }
      canvas.restore();
    }
  }

  void _drawGlyph(Canvas canvas, double radius, Color color) {
    final image = hostGlyph;
    if (glyph == PlatformGlyph.appleLogo && image != null) {
      final target = Rect.fromLTWH(
        -radius * 1.2,
        -radius * 1.5,
        radius * 2.4,
        radius * 3,
      );
      final source = Rect.fromLTWH(
        0,
        0,
        image.width.toDouble(),
        image.height.toDouble(),
      );
      canvas.drawImageRect(
        image,
        source,
        target,
        Paint()
          ..colorFilter = ColorFilter.mode(color, BlendMode.srcIn)
          ..filterQuality = FilterQuality.medium,
      );
      return;
    }
    if (glyph == PlatformGlyph.appleLogo) {
      canvas.drawCircle(Offset.zero, radius * 0.6, Paint()..color = color);
      return;
    }
    canvas.scale(radius * 3);
    final paint = Paint()..color = color;
    canvas.drawPath(Glyphs.androidRobot, paint);
    final stroke = Paint()
      ..color = color
      ..strokeWidth = 1.4 / 28
      ..strokeCap = StrokeCap.round;
    for (final (from, to) in Glyphs.androidAntennae) {
      canvas.drawLine(from, to, stroke);
    }
    final eye = Paint()..color = theme.gradient[1].withValues(alpha: color.a);
    canvas.drawCircle(const Offset(-3.5 / 28, -6 / 28), 0.9 / 28, eye);
    canvas.drawCircle(const Offset(3.5 / 28, -6 / 28), 0.9 / 28, eye);
  }

  @override
  bool shouldRepaint(BackdropPainter oldDelegate) =>
      oldDelegate.theme != theme ||
      oldDelegate.glyph != glyph ||
      oldDelegate.hostGlyph != hostGlyph;
}
