"""Reject deprecated Play SDKs in the actual resolved Android dependency graphs."""
import argparse
import json
from pathlib import Path
import re

MINIMUM = {
    'androidx.activity:activity': '1.10.1',
    'androidx.fragment:fragment': '1.8.9',
}
CONFIGURATIONS = {'debugRuntimeClasspath', 'releaseRuntimeClasspath'}


def version(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d+\.\d+\.\d+', value):
        raise ValueError('Expected an explicit stable SDK version: ' + repr(value))
    return tuple(map(int, value.split('.')))


def verify(report):
    if report.get('schema') != 'lsx4.android-sdk-dependencies.v1':
        raise ValueError('Missing resolved SDK graph schema')
    graphs = report.get('graphs', [])
    if (len(graphs) != len(CONFIGURATIONS)
            or {g.get('configuration') for g in graphs} != CONFIGURATIONS):
        raise ValueError('Both debug and release runtime graphs must be checked')
    selected = {}
    for graph in graphs:
        components = graph.get('components')
        if not isinstance(components, list) or not components:
            raise ValueError('An unresolved/empty dependency graph is not acceptance')
        found = {}
        for component in components:
            coordinate = component['group'] + ':' + component['module']
            if coordinate not in MINIMUM:
                continue
            actual = component['version']
            if version(actual) < version(MINIMUM[coordinate]):
                raise ValueError(f"{graph['configuration']}: {coordinate}:{actual} is obsolete; "
                                 f"require at least {MINIMUM[coordinate]}")
            if coordinate in found and found[coordinate] != actual:
                raise ValueError('Multiple selected versions: ' + coordinate)
            found[coordinate] = actual


        selected[graph['configuration']] = found
    return selected


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--resolved', type=Path, required=True)
    args = parser.parse_args()
    result = verify(json.loads(args.resolved.read_text(encoding='utf-8')))
    print(json.dumps(dict(verified=True, selected=result)))
