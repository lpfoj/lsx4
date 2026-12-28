from pathlib import Path
import subprocess
import tempfile
import unittest
from test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]

class Json2Execution(unittest.TestCase):
    def test_real_provider_guest_abi(self):
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-json2-') as directory:
            exe = Path(directory)/'test.exe'
            sources = [str(ROOT/'tests/ps5_json2_probe.cpp'),
                       str(ROOT/'src/executor/ps5_desktop/json2_provider.cpp')]
            includes = [str(ROOT/'src'), str(ROOT/'externals/json/include')]
            args = ([f'/I{p}' for p in includes] + sources + [f'/Fe:{exe}'] if msvc
                    else ['-I'+p for p in includes]+sources+['-o',str(exe)])
            p = subprocess.run(compiler+args, cwd=directory, env=env, capture_output=True, text=True)
            self.assertEqual(p.returncode,0,p.stdout+p.stderr)
            p = subprocess.run([str(exe)],cwd=directory,capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stdout+p.stderr)

if __name__ == '__main__': unittest.main()
