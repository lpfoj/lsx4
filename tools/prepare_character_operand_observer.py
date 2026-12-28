"""Build and validate the production operand observer on a retained VS."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tests'))
from test_ps4_shader_mbcnt_execution import compiler_command
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--source',type=Path,required=True)
p.add_argument('--out',type=Path,required=True)
p.add_argument('--validator',type=Path,required=True)
a=p.parse_args()
a.out.mkdir(exist_ok=True,parents=True)
compiler,env,msvc=compiler_command()
exe=a.out/'observer-fixture.exe'
src=ROOT/'tools/character_operand_observer_fixture.cpp'
flags=[str(src),f'/Fe:{exe}'] if msvc else [str(src),'-o',str(exe)]
subprocess.run(compiler+flags,cwd=a.out,env=env,check=True)
shader=a.out/'vertex-operands.spv'
r=subprocess.run([str(exe),str(a.source),str(shader)],check=True,capture_output=True,text=True)
mapping=[dict(slot=int(line.split()[0]),ssa=int(line.split()[1])) for line in r.stdout.splitlines()]
(a.out/'mapping.json').write_text(json.dumps(sorted(mapping,key=lambda x:x['slot']),indent=2))
subprocess.run([str(a.validator),'--target-env','vulkan1.3',str(shader)],check=True)
print('VALIDATED',len(mapping),'SSA observations; mutated/truncated inputs rejected')
