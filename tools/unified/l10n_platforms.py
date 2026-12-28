"""Write the shared string table back into both apps, so their native screens get every language.

Called by merge_strings.py. Android: English copies in a locale folder are replaced in place, and
everything a folder lacks (strings, arrays, plurals) goes to a generated `shared_strings.xml` in that
folder (`values-pt-rBR` is generated whole). iOS: every lookup (`L`, `G`, `P`) checks
ReleaseStrings.json first, so a translation is added there whenever the app would otherwise show
English or a raw `@string/` reference for that language.
"""
import json
import os
import re

ANDROID_FOLDERS = {'es': 'values-es', 'fr': 'values-fr', 'de': 'values-de', 'ru': 'values-ru',
                   'zh': 'values-zh-rCN', 'pt-BR': 'values-pt-rBR'}
GENERATED = 'shared_strings.xml'
IOS_LANGUAGES = {'es': 'es', 'fr': 'fr', 'de': 'de', 'pt-BR': 'pt-BR', 'ru': 'ru', 'zh': 'zh-Hans'}

STRING = re.compile(r'(<string\s+name="([^"]+)"([^>]*?)>)(.*?)(</string>)', re.S)
ARRAY = re.compile(r'<string-array\s+name="([^"]+)"[^>]*>(.*?)</string-array>', re.S)
PLURALS = re.compile(r'<plurals\s+name="([^"]+)"[^>]*>(.*?)</plurals>', re.S)
ITEM = re.compile(r'<item[^>]*>(.*?)</item>', re.S)
QUANTITY = re.compile(r'<item\s+quantity="([^"]+)"[^>]*>(.*?)</item>', re.S)
PLACEHOLDER = re.compile(r'%(?:\d+\$)?[,.\d]*[sdf%]|\{[a-zA-Z]+\}')


def escape(text):
    """Inverse of merge_strings.android_text for plain text."""
    out = text.replace('\\', '\\\\').replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
    out = out.replace("'", "\\'").replace('"', '\\"').replace('\n', '\\n').replace('\t', '\\t')
    if out[:1] in ('@', '?'):
        out = '\\' + out
    if text != text.strip() or '  ' in text:
        out = '"' + out + '"'
    return out


def same_placeholders(a, b):
    return sorted(PLACEHOLDER.findall(a)) == sorted(PLACEHOLDER.findall(b))


def _default_entries(res, android_text):
    """Everything values/ declares, in file order: (kind, name, attrs, value)."""
    entries = []
    for path in sorted(os.listdir(os.path.join(res, 'values'))):
        if not path.endswith('.xml'):
            continue
        source = open(os.path.join(res, 'values', path), encoding='utf-8').read()
        for _, name, attrs, raw, _ in STRING.findall(source):
            entries.append(('string', name, attrs, android_text(raw)))
        for name, body in ARRAY.findall(source):
            entries.append(('array', name, '', [android_text(i) for i in ITEM.findall(body)]))
        for name, body in PLURALS.findall(source):
            entries.append(('plurals', name, '', {q: android_text(t) for q, t in QUANTITY.findall(body)}))
    return entries


def write_android(res, merged, android_text, check, android_only=None):
    """Returns the files that are (or, with check, would be) changed."""
    changed = []
    defaults = _default_entries(res, android_text)
    english = {name: value for kind, name, _, value in defaults if kind == 'string'}
    for language, folder in ANDROID_FOLDERS.items():
        table = merged.get(language, {})
        directory = os.path.join(res, folder)
        names = {'string': set(), 'array': set(), 'plurals': set()}
        files = sorted(f for f in os.listdir(directory) if f.endswith('.xml') and f != GENERATED) \
            if os.path.isdir(directory) else []
        for file in files:
            path = os.path.join(directory, file)
            source = open(path, encoding='utf-8').read()
            names['array'].update(n for n, _ in ARRAY.findall(source))
            names['plurals'].update(n for n, _ in PLURALS.findall(source))

            def fix(match):
                names['string'].add(match.group(2))
                current, target = android_text(match.group(4)), table.get(match.group(2))
                default = english.get(match.group(2))

                if current.startswith('@string/'):
                    return match.group(0)
                if target and current == default and target != default and same_placeholders(default, target):
                    return match.group(1) + escape(target) + match.group(5)
                return match.group(0)
            updated = STRING.sub(fix, source)
            if updated != source:
                changed.append(path)
                if not check:
                    open(path, 'w', encoding='utf-8', newline='').write(updated)
        lines = []
        for kind, name, attrs, value in defaults:
            if name in names[kind]:
                continue
            if kind == 'string':
                text = table.get(name)
                if not (text and same_placeholders(value, text)):
                    text = (android_only or {}).get(language, {}).get(name)
                if text and same_placeholders(value, text):
                    keep = ' formatted="false"' if 'formatted="false"' in attrs else ''
                    lines.append(f'    <string name="{name}"{keep}>{escape(text)}</string>')
            elif kind == 'array':
                items = [table.get(f'{name}.{index}') for index in range(len(value))]
                if all(items):
                    lines.append(f'    <string-array name="{name}">')
                    lines += [f'        <item>{escape(item)}</item>' for item in items]
                    lines.append('    </string-array>')
            else:
                items = {q: table.get(f'{name}.{q}') for q in value}
                if all(items.values()):
                    lines.append(f'    <plurals name="{name}">')
                    lines += [f'        <item quantity="{q}">{escape(t)}</item>' for q, t in items.items()]
                    lines.append('    </plurals>')
        path = os.path.join(directory, GENERATED)
        content = ('<?xml version="1.0" encoding="utf-8"?>\n'
                   '<!-- Generated by tools/unified/merge_strings.py from the shared string table'
                   ' (shared/l10n). Do not edit. -->\n<resources>\n' + '\n'.join(lines) + '\n</resources>\n') if lines else None
        old = open(path, encoding='utf-8').read() if os.path.exists(path) else None
        if content != old:
            changed.append(path)
            if not check:
                if content is None:
                    os.remove(path)
                else:
                    os.makedirs(directory, exist_ok=True)
                    open(path, 'w', encoding='utf-8', newline='\n').write(content)
    return changed


def write_ios(resources, merged, check):
    """Adds to ReleaseStrings.json what the iOS lookups would otherwise show in English."""
    tables = {name: json.load(open(os.path.join(resources, name + '.json'), encoding='utf-8'))
              for name in ('ReleaseStrings', 'GoldStrings', 'ConsoleStrings')}
    release = tables['ReleaseStrings']
    keys = []
    for name in ('ReleaseStrings', 'GoldStrings', 'ConsoleStrings'):
        keys += [k for k in tables[name].get('en', {}) if k not in keys]
    for language, code in IOS_LANGUAGES.items():
        target_table = merged.get(language, {})
        for key in keys:

            shown = release.get(code, {}).get(key) or release['en'].get(key)
            if shown is None:
                for name in ('GoldStrings', 'ConsoleStrings'):
                    table = tables[name]
                    if key in table.get('en', {}) or key in table.get(code, {}):
                        shown = table.get(code, {}).get(key) or table['en'].get(key)
                        break
            target = target_table.get(key)
            if target and shown != target and same_placeholders(merged['en'].get(key, target), target):
                release.setdefault(code, {})[key] = target
    path = os.path.join(resources, 'ReleaseStrings.json')
    content = json.dumps(release, ensure_ascii=False, indent=1) + '\n'
    old = open(path, encoding='utf-8').read()
    if content.rstrip('\n') == old.rstrip('\n'):
        return []
    if not check:
        open(path, 'w', encoding='utf-8', newline='\n').write(content)
    return [path]


def stale_translations(merged, translations):
    """Shared translations whose English source text has changed since they were written."""
    source = translations.get('_source', {})
    return sorted(k for k, text in source.items() if k in merged['en'] and merged['en'][k] != text)


def record_sources(merged, translations):
    """Remembers the English text each shared translation was made from (new keys only)."""
    source = translations.setdefault('_source', {})
    for language, values in translations.items():
        if language.startswith('_'):
            continue
        for key in values:
            if key in merged['en'] and key not in source:
                source[key] = merged['en'][key]
    translations['_source'] = dict(sorted(source.items()))
    return translations


def missing_translations(merged, languages, translations):
    """Keys whose text a language lacks, or keeps in English without review."""
    english = merged['en']
    reviewed = translations.get('_same_as_en', {})
    problems = {}
    for language in languages:
        if language == 'en':
            continue
        table = merged.get(language, {})

        optional = {k for k in english if re.search(r'\.(zero|one|two|few|many)$', k)
                    and re.sub(r'\.[a-z]+$', '.other', k) in table}
        bad = [k for k, text in english.items()
               if k not in optional and (
                   not table.get(k, '').strip()
                   or (table[k] == text and re.search('[A-Za-z]{3,}', text)
                       and k not in translations.get(language, {}) and k not in reviewed.get(language, [])))]
        if bad:
            problems[language] = bad
    return problems

