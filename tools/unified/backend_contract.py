"""Backend contract between the Android and iOS emulation trees.

  python tools/unified/backend_contract.py check        # managed option ids agree everywhere
  python tools/unified/backend_contract.py report [funnel-android-dir]
      writes docs/unified/BACKEND_DIVERGENCE.md and docs/unified/RUNTIME_KNOBS.md

Managed optimizations are the settings that reach the emulator core. One option has one id
in five places: shared/catalog/optimizations/managed.json (nativeOption), Android
RuntimeBridge.MANAGED_OPTIMIZATION_*, the runtime switch in both executors
(executor_lsx4_runtime_set_managed_optimization) and the iOS disable mask (bit = id).
`check` fails when they disagree. `report` measures how far the two copies of the core
have drifted: identical files, platform code and plain drift (features on one side only).
"""
import collections
import difflib
import json
import os
import re
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
MANAGED = os.path.join(ROOT, 'shared', 'catalog', 'optimizations', 'managed.json')
ANDROID_BRIDGE = os.path.join(ROOT, 'android-app', 'app', 'src', 'main', 'java', 'app', 'lsx4', 'android',
                              'RuntimeBridge.java')
EXECUTORS = {'android': os.path.join(ROOT, 'src', 'executor'), 'ios': os.path.join(ROOT, 'ios', 'src', 'executor')}
IOS_FUNNEL = os.path.join(ROOT, 'ios', 'funnel-arm', 'src')
APPLE = re.compile(r'__APPLE__|LSX4_APPLE\w*|TARGET_OS_\w+|__MACH__|pthread_jit_write_protect|sys_icache|MAP_JIT|'
                   r'sysctl|MoltenVK|MoltenVk|Metal\b')
ANDROID = re.compile(r'__ANDROID__|LSX4_ANDROID\w*|getauxval|__system_property|AndroidPerformanceHint|ADPF|Adreno|Turnip|'
                     r'Mali\b|PanVK|Panvk')
KNOB = re.compile(r'"((?:LSX4|EXECUTOR|SHADPS4|FEX)_[A-Z0-9_]{3,})"')


def runtime_options(executor):
    text = open(os.path.join(executor, 'native_runtime_api.cpp'), encoding='utf-8', errors='replace').read()
    start = text.index('executor_lsx4_runtime_set_managed_optimization(')
    body = text[start:text.index('default:', start)]
    ids = dict(re.findall(r'constexpr int (\w+) = (\d+);', body))
    names = {}
    for case, chunk in re.findall(r'case (\w+):(.*?)(?=case \w+:|$)', body, re.S):
        name = re.search(r'option_name = "([^"]+)"', chunk)
        if name and case in ids:
            names[name.group(1)] = int(ids[case])
    return names


def check():
    problems = []
    runtime = {side: runtime_options(path) for side, path in EXECUTORS.items()}
    if runtime['android'] != runtime['ios']:
        problems.append(f'executors disagree: android {runtime["android"]} ios {runtime["ios"]}')
    table = runtime['android']
    bridge = {m.group(1).lower(): int(m.group(2)) for m in re.finditer(
        r'MANAGED_OPTIMIZATION_([A-Z0-9_]+)\s*=\s*(\d+);', open(ANDROID_BRIDGE, encoding='utf-8').read())}
    for name, value in bridge.items():
        if table.get(name) != value:
            problems.append(f'RuntimeBridge.MANAGED_OPTIMIZATION_{name.upper()} = {value}, runtime has {table.get(name)}')
    for name, value in table.items():
        if name not in bridge:
            problems.append(f'runtime option {name} = {value} has no RuntimeBridge constant')
    for option in json.load(open(MANAGED, encoding='utf-8'))['options']:
        native = option.get('nativeOption')
        if native is None:
            continue
        name = option['key'].removeprefix('managed_')
        if table.get(name) != native:
            problems.append(f'managed.json {option["key"]} nativeOption {native}, runtime {name} = {table.get(name)}')
    if max(table.values()) >= 32:
        problems.append('the iOS disable mask is 32 bits: option ids must stay below 32')
    for p in problems:
        print('backend contract:', p)
    print('backend contract:', 'ok' if not problems else 'FAILED', f'({len(table)} managed options)')
    return 1 if problems else 0


def files(root):
    return {os.path.relpath(os.path.join(r, f), root).replace(os.sep, '/') for r, _, fs in os.walk(root) for f in fs
            if f.endswith(('.cpp', '.h', '.hpp', '.inl', '.c', '.S', '.mm', '.comp', '.glsl'))}


def hunks(a, b):
    """Diff hunks of two files, each classified as platform code or drift."""
    left = open(a, encoding='utf-8', errors='replace').read().replace('\r\n', '\n').splitlines()
    right = open(b, encoding='utf-8', errors='replace').read().replace('\r\n', '\n').splitlines()
    counts = collections.Counter()
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, left, right, autojunk=False).get_opcodes():
        if tag == 'equal':
            continue
        text = '\n'.join(left[i1:i2] + right[j1:j2])
        apple, android = bool(APPLE.search(text)), bool(ANDROID.search(text))
        kind = 'platform' if apple or android else 'android-only' if tag == 'delete' else \
            'ios-only' if tag == 'insert' else 'changed'
        counts[kind] += (i2 - i1) + (j2 - j1)
    return counts


def compare(android_root, ios_root):
    fa, fi = files(android_root), files(ios_root)
    rows, identical, eol_only = [], 0, []
    for rel in sorted(fa & fi):
        a, b = os.path.join(android_root, rel), os.path.join(ios_root, rel)
        da, db = open(a, 'rb').read(), open(b, 'rb').read()
        if da == db:
            identical += 1
            continue
        if da.replace(b'\r\n', b'\n') == db.replace(b'\r\n', b'\n'):
            eol_only.append(rel)
            continue
        if len(da) + len(db) > 12_000_000:
            rows.append((rel, collections.Counter({'changed': -1})))
            continue
        rows.append((rel, hunks(a, b)))
    return fa, fi, identical, eol_only, rows


def section(title, android_root, ios_root):
    fa, fi, identical, eol, rows = compare(android_root, ios_root)
    totals = collections.Counter()
    for _, c in rows:
        totals.update({k: v for k, v in c.items() if v > 0})
    lines = [f'## {title}', '',
             f'Files: Android {len(fa)}, iOS {len(fi)}; identical {identical}, line endings only {len(eol)}, '
             f'different {len(rows)}, Android only {len(fa - fi)}, iOS only {len(fi - fa)}.', '',
             'Changed lines in the different files: ' + ', '.join(f'{k} {v}' for k, v in sorted(totals.items())) + '.', '',
             '| File | platform | changed | Android only | iOS only |', '|---|---|---|---|---|']
    for rel, c in sorted(rows, key=lambda r: -sum(v for v in r[1].values() if v > 0)):
        lines.append(f'| `{rel}` | {c.get("platform", 0)} | {c.get("changed", 0)} | {c.get("android-only", 0)} | '
                     f'{c.get("ios-only", 0)} |')
    by_dir = collections.Counter(p.split('/')[0] for p in fa - fi)
    lines += ['', 'Android-only files by directory: ' + ', '.join(f'{d} {n}' for d, n in by_dir.most_common()) + '.',
              '', 'iOS-only files: ' + ', '.join(f'`{p}`' for p in sorted(fi - fa)) + '.', '']
    return lines


def knobs(root):
    found = set()
    for r, _, fs in os.walk(root):
        for f in fs:
            if f.endswith(('.cpp', '.h', '.hpp', '.inl', '.mm', '.c')):
                found |= set(KNOB.findall(open(os.path.join(r, f), encoding='utf-8', errors='replace').read()))
    return found


def report(funnel_android):
    out = ['# Backend divergence between the Android and iOS trees', '',
           'Generated by `tools/unified/backend_contract.py report`. *platform*: hunks naming a platform API or',
           'GPU/driver (the thin layer, expected to stay); *changed / Android only / iOS only*: drift, i.e.',
           'work done on one side and not yet carried to the other (to be driven to zero, see',
           'EMULATION_CONTRACT.md).', '']
    out += section('Executor (CPU translation, runtime API): `src/executor` vs `ios/src/executor`',
                   EXECUTORS['android'], EXECUTORS['ios'])
    if funnel_android:
        out += section('funnel-arm (HLE, GPU, shader recompiler): `funnel-arm/src` vs `ios/funnel-arm/src`',
                       os.path.join(funnel_android, 'src'), IOS_FUNNEL)
    path = os.path.join(ROOT, 'docs', 'unified', 'BACKEND_DIVERGENCE.md')
    open(path, 'w', encoding='utf-8', newline='\n').write('\n'.join(out) + '\n')

    trees = {'Android executor': EXECUTORS['android'], 'iOS executor': EXECUTORS['ios'], 'iOS funnel-arm': IOS_FUNNEL}
    if funnel_android:
        trees['Android funnel-arm'] = os.path.join(funnel_android, 'src')
    found = {name: knobs(root) for name, root in trees.items()}
    lines = ['# Runtime knobs (environment variables) each backend tree reads', '',
             'Generated by `tools/unified/backend_contract.py report`. A knob read by one tree only is either',
             'platform-specific (Apple/Android in its name) or a change not yet carried to the other platform.', '']
    for left, right in (('Android executor', 'iOS executor'), ('Android funnel-arm', 'iOS funnel-arm')):
        if left not in found or right not in found:
            continue
        a, b = found[left], found[right]
        lines += [f'## {left} / {right}', '', f'Both {len(a & b)}, {left} only {len(a - b)}, {right} only {len(b - a)}.', '']
        for title, names in ((f'{left} only', a - b), (f'{right} only', b - a)):
            if names:
                lines += [f'**{title}:** ' + ', '.join(f'`{n}`' for n in sorted(names)), '']
    path = os.path.join(ROOT, 'docs', 'unified', 'RUNTIME_KNOBS.md')
    open(path, 'w', encoding='utf-8', newline='\n').write('\n'.join(lines) + '\n')
    print('wrote BACKEND_DIVERGENCE.md and RUNTIME_KNOBS.md')
    return 0


if __name__ == '__main__':
    command = sys.argv[1] if len(sys.argv) > 1 else 'check'
    sys.exit(check() if command == 'check' else report(sys.argv[2] if len(sys.argv) > 2 else None))
