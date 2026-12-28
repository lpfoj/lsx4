import 'dart:ui' as ui;

import 'package:flutter/widgets.dart';

import '../../theme/theme_scope.dart';

class GlassSurface extends StatelessWidget {
  const GlassSurface({
    super.key,
    this.radius = 14,
    this.selected = false,
    this.child,
  });

  final double radius;
  final bool selected;
  final Widget? child;

  @override
  Widget build(BuildContext context) {
    final theme = ThemeScope.of(context);
    final shape = BorderRadius.circular(radius);
    final reduceTransparency = MediaQuery.highContrastOf(context);
    final body = DecoratedBox(
      decoration: BoxDecoration(
        borderRadius: shape,
        color: reduceTransparency
            ? const Color(0xff1a1a1a)
            : Color.alphaBlend(
                theme.accent.withValues(alpha: selected ? 0.075 : 0.025),
                const Color(0xff000000)
                    .withValues(alpha: theme.isLight ? 0.04 : 0.12),
              ),
      ),
      child: CustomPaint(
        foregroundPainter: _HairlinePainter(
          radius: radius,
          accent: theme.accent,
          selected: selected,
        ),
        child: child,
      ),
    );
    if (reduceTransparency) return ClipRRect(borderRadius: shape, child: body);
    return ClipRRect(
      borderRadius: shape,
      child: BackdropFilter.grouped(
        filter: ui.ImageFilter.blur(sigmaX: 9, sigmaY: 9),
        child: body,
      ),
    );
  }
}

class _HairlinePainter extends CustomPainter {
  _HairlinePainter({
    required this.radius,
    required this.accent,
    required this.selected,
  });

  final double radius;
  final Color accent;
  final bool selected;

  @override
  void paint(Canvas canvas, Size size) {
    final width = selected ? 1.4 : 0.5;
    final rect = (Offset.zero & size).deflate(width / 2);
    canvas.drawRRect(
      RRect.fromRectAndRadius(rect, Radius.circular(radius)),
      Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = width
        ..shader = ui.Gradient.linear(
          rect.topLeft,
          rect.bottomRight,
          [
            const Color(0xffffffff).withValues(alpha: selected ? 0.55 : 0.14),
            accent.withValues(alpha: selected ? 0.5 : 0.07),
            const Color(0xffffffff).withValues(alpha: 0.06),
          ],
          const [0, 0.5, 1],
        ),
    );
  }

  @override
  bool shouldRepaint(_HairlinePainter oldDelegate) =>
      oldDelegate.radius != radius ||
      oldDelegate.accent != accent ||
      oldDelegate.selected != selected;
}
