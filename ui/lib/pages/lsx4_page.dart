import 'package:flutter/material.dart';

import '../app_services.dart';
import '../core/strings.dart';
import '../home/backdrop/home_backdrop.dart';
import '../home/widgets/glass_surface.dart';
import '../theme/theme_scope.dart';

class Lsx4Page extends StatelessWidget {
  const Lsx4Page({
    super.key,
    required this.title,
    required this.child,
    this.actions = const [],
  });

  final String title;
  final Widget child;
  final List<Widget> actions;

  @override
  Widget build(BuildContext context) {
    final theme = ThemeScope.of(context);
    final services = AppServices.of(context);
    final s = StringsScope.of(context);
    return Scaffold(
      backgroundColor: theme.gradient[1],
      body: Stack(
        fit: StackFit.expand,
        children: [
          HomeBackdrop(
            theme: theme,
            glyph: services.platform.homeGlyph,
            animated: false,
          ),
          SafeArea(
            bottom: false,
            child: BackdropGroup(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(20, 12, 20, 0),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    GlassSurface(
                      radius: 16,
                      child: Row(
                        children: [
                          IconButton(
                            icon: const Icon(Icons.arrow_back),
                            color: theme.foreground,
                            tooltip: s.text('back', 'Back'),
                            onPressed: () => Navigator.of(context).maybePop(),
                          ),
                          Expanded(
                            child: Text(
                              title,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                fontSize: 19,
                                fontWeight: FontWeight.w500,
                                color: theme.foreground,
                              ),
                            ),
                          ),
                          ...actions,
                        ],
                      ),
                    ),
                    const SizedBox(height: 14),
                    Expanded(child: child),
                  ],
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class PageCard extends StatelessWidget {
  const PageCard({
    super.key,
    required this.child,
    this.padding = const EdgeInsets.all(14),
  });

  final Widget child;
  final EdgeInsets padding;

  @override
  Widget build(BuildContext context) => GlassSurface(
    radius: 16,
    child: Padding(padding: padding, child: child),
  );
}

class PageMessage extends StatelessWidget {
  const PageMessage({
    super.key,
    required this.text,
    this.action,
    this.onAction,
  });

  final String text;
  final String? action;
  final VoidCallback? onAction;

  @override
  Widget build(BuildContext context) {
    final theme = ThemeScope.of(context);
    return Center(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            text,
            textAlign: TextAlign.center,
            style: TextStyle(color: theme.foreground.withValues(alpha: 0.8)),
          ),
          if (action != null) ...[
            const SizedBox(height: 12),
            OutlinedButton(onPressed: onAction, child: Text(action!)),
          ],
        ],
      ),
    );
  }
}
