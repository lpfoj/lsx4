import 'package:flutter/material.dart';

import '../pages/lsx4_page.dart';
import '../theme/theme_scope.dart';

class SettingsSection extends StatelessWidget {
  const SettingsSection({
    super.key,
    this.title,
    required this.children,
    this.footer,
  });

  final String? title;
  final List<Widget> children;
  final String? footer;

  @override
  Widget build(BuildContext context) {
    final theme = ThemeScope.of(context);
    final rows = [for (final child in children) child];
    return Padding(
      padding: const EdgeInsets.only(bottom: 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (title != null)
            Padding(
              padding: const EdgeInsets.fromLTRB(6, 0, 6, 6),
              child: Text(
                title!.toUpperCase(),
                style: TextStyle(
                  fontSize: 12,
                  letterSpacing: 0.6,
                  color: theme.foreground.withValues(alpha: 0.65),
                ),
              ),
            ),
          PageCard(
            padding: const EdgeInsets.symmetric(vertical: 4),

            child: Material(
              type: MaterialType.transparency,
              child: Column(
                children: [
                  for (var i = 0; i < rows.length; i++) ...[
                    if (i > 0)
                      Divider(
                        height: 1,
                        indent: 16,
                        color: theme.foreground.withValues(alpha: 0.12),
                      ),
                    rows[i],
                  ],
                ],
              ),
            ),
          ),
          if (footer != null && footer!.isNotEmpty) SettingsHint(footer!),
        ],
      ),
    );
  }
}

class SettingsHint extends StatelessWidget {
  const SettingsHint(this.text, {super.key});

  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.fromLTRB(6, 6, 6, 0),
    child: Text(
      text,
      style: TextStyle(
        fontSize: 12,
        color: ThemeScope.of(context).foreground.withValues(alpha: 0.65),
      ),
    ),
  );
}

class SettingsLink extends StatelessWidget {
  const SettingsLink({
    super.key,
    required this.icon,
    required this.title,
    this.value,
    required this.onTap,
  });

  final IconData icon;
  final String title;
  final String? value;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final theme = ThemeScope.of(context);
    return ListTile(
      leading: Icon(icon, color: theme.accent),
      title: Text(title, style: TextStyle(color: theme.foreground)),
      trailing: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (value != null)
            ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 150),
              child: Text(
                value!,
                overflow: TextOverflow.ellipsis,
                style: TextStyle(
                  color: theme.foreground.withValues(alpha: 0.6),
                ),
              ),
            ),
          Icon(
            Icons.chevron_right,
            color: theme.foreground.withValues(alpha: 0.5),
          ),
        ],
      ),
      onTap: onTap,
    );
  }
}

class SettingsSwitch extends StatelessWidget {
  const SettingsSwitch({
    super.key,
    required this.title,
    required this.value,
    required this.onChanged,
    this.subtitle,
    this.caption,
  });

  final String title;
  final bool value;
  final ValueChanged<bool>? onChanged;
  final String? subtitle;

  final String? caption;

  @override
  Widget build(BuildContext context) {
    final theme = ThemeScope.of(context);
    final secondary = TextStyle(
      fontSize: 12,
      color: theme.foreground.withValues(alpha: 0.65),
    );
    return SwitchListTile(
      value: value,
      onChanged: onChanged,
      activeThumbColor: theme.accent,
      title: Text(
        title,
        style: TextStyle(
          color: theme.foreground.withValues(
            alpha: onChanged == null ? 0.5 : 1,
          ),
        ),
      ),
      subtitle: subtitle == null && caption == null
          ? null
          : Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                if (subtitle != null && subtitle!.isNotEmpty)
                  Text(subtitle!, style: secondary),
                if (caption != null)
                  Text(
                    caption!,
                    style: secondary.copyWith(fontStyle: FontStyle.italic),
                  ),
              ],
            ),
    );
  }
}

class SettingsChoice<T> extends StatelessWidget {
  const SettingsChoice({
    super.key,
    required this.title,
    required this.value,
    required this.options,
    required this.onChanged,
    this.caption,
  });

  final String title;
  final T value;
  final List<(T, String)> options;
  final ValueChanged<T>? onChanged;
  final String? caption;

  @override
  Widget build(BuildContext context) {
    final theme = ThemeScope.of(context);
    return ListTile(
      title: Text(title, style: TextStyle(color: theme.foreground)),
      subtitle: caption == null
          ? null
          : Text(
              caption!,
              style: TextStyle(
                fontSize: 12,
                fontStyle: FontStyle.italic,
                color: theme.foreground.withValues(alpha: 0.65),
              ),
            ),
      trailing: DropdownButton<T>(
        value: options.any((option) => option.$1 == value)
            ? value
            : options.first.$1,
        underline: const SizedBox.shrink(),
        dropdownColor: theme.gradient[1],
        style: TextStyle(color: theme.foreground),
        items: [
          for (final (option, label) in options)
            DropdownMenuItem(value: option, child: Text(label)),
        ],
        onChanged: onChanged == null
            ? null
            : (next) => next == null ? null : onChanged!(next),
      ),
    );
  }
}

class SettingsInfo extends StatelessWidget {
  const SettingsInfo({super.key, required this.title, required this.value});

  final String title;
  final String value;

  @override
  Widget build(BuildContext context) {
    final theme = ThemeScope.of(context);
    return ListTile(
      title: Text(title, style: TextStyle(color: theme.foreground)),
      trailing: Text(
        value,
        style: TextStyle(color: theme.foreground.withValues(alpha: 0.65)),
      ),
    );
  }
}
