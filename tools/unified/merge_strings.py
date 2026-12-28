"""Merge Android strings.xml and the iOS string tables into the Flutter string table.

Output: ui/assets/l10n/strings.json  {locale: {key: text}}
Report: docs/unified/STRING_CONFLICTS.md (same key, different English text).

iOS is the visual model, so on a conflict the iOS text and its translations win, except
for keys of Android-only features (ANDROID_OWNED, see PLATFORM_DIVERGENCES.md). Every
conflict is listed in the report. Keys that exist on one platform only are kept.
Strings only the shared UI needs live in shared/l10n/ui.json and win over both apps.
"""
import glob
import html
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import l10n_platforms  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
ANDROID_RES = os.path.join(ROOT, 'android-app', 'app', 'src', 'main', 'res')
IOS_RESOURCES = os.path.join(ROOT, 'ios', 'LSX4iOS', 'Resources')
IOS_STRINGS = os.path.join(IOS_RESOURCES, 'GoldStrings.json')
IOS_CONSOLE_STRINGS = os.path.join(IOS_RESOURCES, 'ConsoleStrings.json')
IOS_RELEASE_STRINGS = os.path.join(IOS_RESOURCES, 'ReleaseStrings.json')
UI_STRINGS = os.path.join(ROOT, 'shared', 'l10n', 'ui.json')

TRANSLATIONS = os.path.join(ROOT, 'shared', 'l10n', 'translations.json')

LANGUAGES = ('en', 'es', 'fr', 'de', 'pt-BR', 'ru', 'zh')
OUT = os.path.join(ROOT, 'ui', 'assets', 'l10n', 'strings.json')
REPORT = os.path.join(ROOT, 'docs', 'unified', 'STRING_CONFLICTS.md')

ANDROID_LOCALES = {'values': 'en', 'values-ru': 'ru', 'values-de': 'de', 'values-es': 'es',
                   'values-fr': 'fr', 'values-zh-rCN': 'zh'}
IOS_LOCALES = {'en': 'en', 'ru': 'ru', 'de': 'de', 'es': 'es', 'fr': 'fr', 'zh-Hans': 'zh',
               'pt': 'pt', 'pt-BR': 'pt-BR'}


ANDROID_OWNED = re.compile(r'^(optimization_vulkan_driver|menu_fps_sample_scope$)')
STRING = re.compile(r'<string\s+name="([^"]+)"[^>]*?(?:/>|>(.*?)</string>)', re.S)

ARRAY = re.compile(r'<string-array\s+name="([^"]+)"[^>]*>(.*?)</string-array>', re.S)
ITEM = re.compile(r'<item[^>]*>(.*?)</item>', re.S)

PLURALS = re.compile(r'<plurals\s+name="([^"]+)"[^>]*>(.*?)</plurals>', re.S)
QUANTITY = re.compile(r'<item\s+quantity="([^"]+)"[^>]*>(.*?)</item>', re.S)


def android_text(raw):
    text = re.sub(r'<!\[CDATA\[(.*?)\]\]>', lambda m: m.group(1), raw or '', flags=re.S)
    text = html.unescape(re.sub(r'<[^>]+>', '', text)).strip()
    if len(text) >= 2 and text[0] == text[-1] == '"':
        text = text[1:-1]
    return re.sub(r'\\(u[0-9a-fA-F]{4}|.)', lambda m: chr(int(m.group(1)[1:], 16)) if m.group(1)[0] == 'u'
                  else {'n': '\n', 't': '\t'}.get(m.group(1), m.group(1)), text)


def read_android():
    table = {}
    for folder, locale in ANDROID_LOCALES.items():
        for path in sorted(glob.glob(os.path.join(ANDROID_RES, folder, '*.xml'))):
            source = open(path, encoding='utf-8').read()
            for name, raw in STRING.findall(source):
                table.setdefault(locale, {})[name] = android_text(raw)
            for name, items in ARRAY.findall(source):
                for index, raw in enumerate(ITEM.findall(items)):
                    table.setdefault(locale, {})[f'{name}.{index}'] = android_text(raw)
            for name, items in PLURALS.findall(source):
                for quantity, raw in QUANTITY.findall(items):
                    table.setdefault(locale, {})[f'{name}.{quantity}'] = android_text(raw)

    for locale, values in table.items():
        for key, text in values.items():
            for _ in range(4):
                ref = re.fullmatch(r'@string/([A-Za-z0-9_.]+)', text)
                if not ref:
                    break
                text = values.get(ref.group(1), table['en'].get(ref.group(1), text))
            values[key] = text
    return table


def read_ios():
    """Same priority as the iOS app: ReleaseStrings over GoldStrings over ConsoleStrings.

    ConsoleStrings keys are often the Russian source phrase; Russian falls back to the key.
    """
    table = {}
    for path in (IOS_CONSOLE_STRINGS, IOS_STRINGS, IOS_RELEASE_STRINGS):
        for locale, values in json.load(open(path, encoding='utf-8')).items():
            if locale in IOS_LOCALES:
                table.setdefault(IOS_LOCALES[locale], {}).update(values)
    russian = table.setdefault('ru', {})
    for key in table.get('en', {}):
        if key not in russian and re.search('[А-Яа-яЁё]', key):
            russian[key] = key
    return table


def main():
    check = sys.argv[1:] == ['check']
    android, ios = read_android(), read_ios()
    shared_ui = json.load(open(UI_STRINGS, encoding='utf-8')) if os.path.exists(UI_STRINGS) else {}
    translations = json.load(open(TRANSLATIONS, encoding='utf-8')) if os.path.exists(TRANSLATIONS) else {}
    en_android, en_ios = android.get('en', {}), ios.get('en', {})
    conflicts = sorted(k for k in en_android.keys() & en_ios.keys() if en_android[k] != en_ios[k])
    ios_wins = [k for k in conflicts if not ANDROID_OWNED.match(k)]
    merged = {}
    for locale in sorted(set(android) | set(ios)):
        values = dict(android.get(locale, {}))
        for key, text in ios.get(locale, {}).items():
            if not (ANDROID_OWNED.match(key) and key in en_android):
                values[key] = text
        for key in ios_wins:
            if key in values and key not in ios.get(locale, {}) and locale != 'en':
                del values[key]
        values.update(translations.get(locale, {}))
        values.update(shared_ui.get(locale, {}))
        merged[locale] = dict(sorted(values.items()))

    for locale, values in merged.items():
        for key, text in values.items():
            for _ in range(4):
                ref = re.fullmatch(r'@string/([A-Za-z0-9_.]+)', text.strip())
                if not ref:
                    break
                text = values.get(ref.group(1)) or merged['en'].get(ref.group(1), text)
            values[key] = text
    table = json.dumps(merged, ensure_ascii=False, indent=1, sort_keys=True) + '\n'
    stale = [] if os.path.exists(OUT) and open(OUT, encoding='utf-8').read() == table else [OUT]

    stale += l10n_platforms.write_android(ANDROID_RES, merged, android_text, check,
                                          translations.get('_android', {}))
    stale += l10n_platforms.write_ios(IOS_RESOURCES, merged, check)

    recorded = json.dumps(l10n_platforms.record_sources(merged, json.loads(json.dumps(translations))),
                          ensure_ascii=False, indent=1) + '\n'
    if not os.path.exists(TRANSLATIONS) or open(TRANSLATIONS, encoding='utf-8').read() != recorded:
        stale.append(TRANSLATIONS)
        if not check:
            open(TRANSLATIONS, 'w', encoding='utf-8', newline='\n').write(recorded)
    missing = l10n_platforms.missing_translations(merged, LANGUAGES, translations)
    stale_sources = l10n_platforms.stale_translations(merged, translations)
    if stale_sources:
        missing['stale'] = stale_sources
    if check:
        for language, keys in missing.items():
            label = 'translations made from an English text that has changed' if language == 'stale' \
                else 'keys without a reviewed translation'
            print(f'{language}: {len(keys)} {label}, e.g. {keys[:5]}')
        for path in stale:
            print('out of date:', os.path.relpath(path, ROOT))
        print('strings check:', 'ok' if not missing and not stale else 'FAILED (run tools/unified/merge_strings.py)')
        return 1 if missing or stale else 0
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8', newline='\n') as f:
        f.write(table)
    for language, keys in missing.items():
        print(f'warning: {language} lacks {len(keys)} reviewed translations, e.g. {keys[:5]}')
    os.makedirs(os.path.dirname(REPORT), exist_ok=True)
    with open(REPORT, 'w', encoding='utf-8', newline='\n') as f:
        f.write('# String keys whose English text differs between Android and iOS\n\n')
        f.write('Generated by `tools/unified/merge_strings.py`. `ui/` uses the iOS text unless the key belongs\n')
        f.write('to an Android-only feature. Each row is either a real platform difference (add it to\n')
        f.write('PLATFORM_DIVERGENCES.md and give it a platform-specific key) or a wording drift to settle.\n\n')
        f.write('| Key | Used | iOS | Android |\n|---|---|---|---|\n')
        for key in conflicts:
            cell = lambda s: s.replace('|', '\\|').replace('\n', ' ')
            used = 'Android' if ANDROID_OWNED.match(key) else 'iOS'
            f.write(f'| `{key}` | {used} | {cell(en_ios[key])} | {cell(en_android[key])} |\n')
    only_android = len(en_android.keys() - en_ios.keys())
    only_ios = len(en_ios.keys() - en_android.keys())
    print(f'locales {list(merged)}; en keys {len(merged["en"])}; shared {len(en_android.keys() & en_ios.keys())}; '
          f'android-only {only_android}; ios-only {only_ios}; conflicts {len(conflicts)}')


if __name__ == '__main__':
    sys.exit(main())
