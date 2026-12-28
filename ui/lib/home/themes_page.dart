import 'package:flutter/material.dart';

import '../app_services.dart';
import '../core/strings.dart';
import '../pages/lsx4_page.dart';
import '../settings/widgets.dart';
import '../theme/catalog.dart';
import '../theme/theme_scope.dart';
import 'backdrop/home_backdrop.dart';
import 'home_model.dart';

class ThemesPage extends StatefulWidget {
  const ThemesPage({super.key, required this.model});

  static const visualEffects = 'ui.visualEffects';

  final HomeModel model;

  @override
  State<ThemesPage> createState() => _ThemesPageState();
}

class _ThemesPageState extends State<ThemesPage> {
  late int _preview = widget.model.theme.index;
  bool? _visualEffects;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final services = AppServices.of(context);
    if (_visualEffects != null || !services.info.can('themes.visualEffects')) {
      return;
    }
    _visualEffects = true;
    services.host.preferences([ThemesPage.visualEffects]).then((values) {
      if (mounted) {
        setState(
          () => _visualEffects =
              values[ThemesPage.visualEffects] as bool? ?? true,
        );
      }
    });
  }

  @override
  Widget build(BuildContext context) {
    final s = StringsScope.of(context);
    final services = AppServices.of(context);
    final model = widget.model;
    final count = services.edition.visibleThemeCount(themeCatalogue.length);
    final preview = themeCatalogue[_preview.clamp(0, count - 1)];
    final applied = model.theme.index;
    return ThemeScope(
      theme: preview,
      child: Builder(
        builder: (context) => Lsx4Page(
          title: s.text('menu_themes_card', 'Themes'),
          child: Column(
            children: [
              Expanded(
                child: GridView.builder(
                  padding: EdgeInsets.zero,
                  gridDelegate: SliverGridDelegateWithFixedCrossAxisCount(
                    crossAxisCount: MediaQuery.sizeOf(context).width < 600
                        ? 2
                        : 4,
                    mainAxisSpacing: 12,
                    crossAxisSpacing: 12,
                    childAspectRatio: 0.85,
                  ),
                  itemCount: count,
                  itemBuilder: (context, index) {
                    final theme = themeCatalogue[index];
                    final selected = index == preview.index;
                    return Semantics(
                      button: true,
                      selected: selected,
                      label: s.text(theme.labelKey, theme.fallbackLabel),
                      child: GestureDetector(
                        onTap: () => setState(() => _preview = index),
                        child: DecoratedBox(
                          position: DecorationPosition.foreground,
                          decoration: BoxDecoration(
                            borderRadius: BorderRadius.circular(16),
                            border: Border.all(
                              color: selected ? theme.accent : Colors.white24,
                              width: selected ? 3 : 1,
                            ),
                          ),
                          child: ClipRRect(
                            borderRadius: BorderRadius.circular(16),
                            child: Stack(
                              fit: StackFit.expand,
                              children: [
                                HomeBackdrop(
                                  theme: theme,
                                  glyph: model.platform.homeGlyph,
                                  hostGlyph: model.hostGlyph,
                                  animated: selected,
                                ),
                                Padding(
                                  padding: const EdgeInsets.all(12),
                                  child: Column(
                                    crossAxisAlignment:
                                        CrossAxisAlignment.start,
                                    children: [
                                      const Spacer(),
                                      Text(
                                        s.text(
                                          theme.labelKey,
                                          theme.fallbackLabel,
                                        ),
                                        maxLines: 1,
                                        overflow: TextOverflow.ellipsis,
                                        style: TextStyle(
                                          fontSize: 15,
                                          fontWeight: FontWeight.w500,
                                          color: theme.foreground,
                                        ),
                                      ),
                                      if (index == applied)
                                        Row(
                                          children: [
                                            Icon(
                                              Icons.check_circle,
                                              size: 14,
                                              color: theme.accent,
                                            ),
                                            const SizedBox(width: 4),
                                            Text(
                                              s.text(
                                                'menu_selected',
                                                'Selected',
                                              ),
                                              style: TextStyle(
                                                fontSize: 12,
                                                color: theme.accent,
                                              ),
                                            ),
                                          ],
                                        ),
                                    ],
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ),
                      ),
                    );
                  },
                ),
              ),
              if (_visualEffects case final enabled?)
                SettingsSwitch(
                  title: s.text('skin_effects', 'Decorative effects'),
                  value: enabled,
                  onChanged: (value) {
                    setState(() => _visualEffects = value);
                    services.host.setPreference(
                      ThemesPage.visualEffects,
                      value,
                    );
                  },
                ),
              Padding(
                padding: EdgeInsets.only(
                  top: 10,
                  bottom: 10 + MediaQuery.paddingOf(context).bottom,
                ),
                child: Row(
                  children: [
                    Expanded(
                      child: Text(
                        s.text(preview.labelKey, preview.fallbackLabel),
                        style: TextStyle(
                          fontSize: 17,
                          fontWeight: FontWeight.w600,
                          color: preview.foreground,
                        ),
                      ),
                    ),
                    FilledButton(
                      onPressed: preview.index == applied
                          ? null
                          : () => setState(() => model.setTheme(preview.index)),
                      child: Text(s.text('menu_apply', 'Apply')),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
