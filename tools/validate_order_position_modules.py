"""Validate the observed bridge against both retained live VS permutations."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tests'))
from test_ps4_shader_mbcnt_execution import compiler_command

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--modules', type=Path, required=True)
p.add_argument('--out', type=Path, required=True)
a = p.parse_args()
a.out.mkdir(exist_ok=False)
compiler, env, msvc = compiler_command()
exe = a.out/'lower.exe'
include = ROOT/'funnel-arm/src'
source = ROOT/'tools/manual_interpolation_roundtrip_lower.cpp'
args = [f'/I{include}', str(source), f'/Fe:{exe}'] if msvc else ['-I', str(include), str(source), '-o', str(exe)]
subprocess.run(compiler+args, env=env, cwd=a.out, check=True)
validator = Path(os.environ['LOCALAPPDATA'])/'Android/Sdk/ndk/29.0.14206865/shader-tools/windows-x86_64/spirv-val.exe'
for permutation in (0, 1):
    vertex = a.modules/f'ca23f108-p{permutation}-bridge.bin'
    pixel = a.modules/'03c48db6-p0-bridge.bin'
    for variant in ('baseline', 'positions'):
        fs = a.out/f'p{permutation}-{variant}.frag.spv'
        gs = a.out/f'p{permutation}-{variant}.geom.spv'
        command = [str(exe), str(vertex), str(pixel), str(fs), str(gs)]
        if variant == 'positions':
            command.append('--positions')
        subprocess.run(command, check=True)
        for module in (gs, fs):


            target = 'vulkan1.1' if module == gs else 'vulkan1.3'
            subprocess.run([str(validator), '--target-env', target, str(module)], check=True)
    assert (a.out/f'p{permutation}-baseline.frag.spv').read_bytes() == (a.out/f'p{permutation}-positions.frag.spv').read_bytes()
print('Both actual retained permutations validate; fragment bytes unchanged. Not live gameplay proof.')
