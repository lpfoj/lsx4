"""Verify the actual PS5 compile recipe retains all resident handoff switches."""
import argparse
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def expected(root=ROOT):
    source = (root / 'cmake/PS5ResidentParity.cmake').read_text(encoding='utf-8')
    groups = re.findall(r'set_property\(SOURCE src/executor/ps5_desktop/(\w+)\.cpp APPEND PROPERTY COMPILE_DEFINITIONS\s+(.*?)\)', source, re.S)
    result = {name: set(re.findall(r'LSX4_PS5_\w+=1', flags)) for name, flags in groups}
    if set(result) != {'runtime_api', 'vulkan_presenter', 'gen5_compute_recompiler'} or any(not v for v in result.values()):
        raise ValueError('Incomplete resident compile profile')
    return result


def verify(recipe, root=ROOT):
    result = {}
    for name, required in expected(root).items():
        blocks = [b.strip() for b in re.split(r'\r?\n\r?\n', recipe)
                  if b.strip().startswith('build ') and f'/ps5_desktop/{name}.cpp' in b
                  and 'CXX_COMPILER' in b.strip().splitlines()[0]]
        if len(blocks) != 1 or 'lsx4_executor_ps5_android' not in blocks[0].splitlines()[0]:
            raise ValueError('Missing or ambiguous PS5 compile rule: ' + name)
        actual = set(re.findall(r'-D(LSX4_PS5_\w+=1)(?:\s|$)', blocks[0]))
        if required - actual or not re.search(r'^  FLAGS = .* -g0(?:\s|$)', blocks[0], re.M):
            raise ValueError('Resident PS5 profile missing for ' + name + ': ' + ', '.join(sorted(required - actual)))
        result[name] = sorted(required)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--recipe', type=Path, required=True)
    args = parser.parse_args()
    result = verify(args.recipe.read_text(encoding='utf-8'))
    print('PS5 resident compile profile PASS: ' + ', '.join(f'{k}={len(v)}' for k, v in result.items()))
