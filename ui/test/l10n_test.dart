import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:lsx4_ui/settings/settings_pages.dart';

void main() {
  test('every string exists in every language both apps offer (D-28)', () {
    final table =
        (jsonDecode(
          File('assets/l10n/strings.json').readAsStringSync(),
        ) as Map<String, Object?>).map(
          (locale, values) => MapEntry(
            locale,
            (values as Map<String, Object?>).cast<String, String>(),
          ),
        );
    final english = table['en']!;

    bool optionalPlural(String key, Map<String, String> values) =>
        RegExp(r'\.(zero|one|two|few|many)$').hasMatch(key) &&
        values.containsKey(key.replaceFirst(RegExp(r'\.[a-z]+$'), '.other'));
    for (final (language, _) in languageChoices) {
      final values = table[language];
      expect(values, isNotNull, reason: language);
      final missing = [
        for (final key in english.keys)
          if ((values![key] ?? '').trim().isEmpty &&
              !optionalPlural(key, values))
            key,
      ];
      expect(missing, isEmpty, reason: '$language lacks ${missing.take(10)}');
    }
  });

  test('both platforms offer the same languages', () {
    expect(
      [for (final (tag, _) in languageChoices) tag],
      ['en', 'es', 'fr', 'de', 'pt-BR', 'ru', 'zh'],
    );
  });
}
