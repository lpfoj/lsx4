"""Run the actual upstream provenance/SRT suite including new wide pointer cases."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from test_ps4_shader_mbcnt_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
DEP = ROOT / 'third_party/gen5_shader_translator'

class WideProvenance(unittest.TestCase):
    def test_production_tracker_srt_aliases_and_all_constant_shift_counts(self):
        compiler, env, msvc = compiler_command()
        sources = [DEP/'src/graphics/shader/recompiler/ScalarProvenance.cpp',
                   DEP/'src/graphics/shader/recompiler/SrtWalker.cpp',
                   ROOT/'tests/fixtures/gen5_scalar_provenance/ScalarProvenanceTests.cpp']
        includes = [ROOT/'src/executor/ps5_desktop/translator_compat',
                    ROOT/'build/android-arm64-ps5both/generated/gen5_translator', DEP/'src', ROOT/'externals/fmt/include']
        with tempfile.TemporaryDirectory(prefix='lsx4-ps5-wide-provenance-') as temp:
            exe = Path(temp)/'tests.exe'
            if msvc:
                flags = ['/DFMT_HEADER_ONLY=1','/utf-8','/bigobj']+[f'/I{p}' for p in includes]
                flags += [str(p) for p in sources]+[f'/Fe:{exe}']
            else:
                flags = ['-DFMT_HEADER_ONLY=1']+[f'-I{p}' for p in includes]
                flags += [str(p) for p in sources]+['-o',str(exe)]
            built = subprocess.run(compiler+flags,cwd=temp,env=env,capture_output=True,text=True)
            self.assertEqual(built.returncode,0,built.stdout+built.stderr)
            run = subprocess.run([str(exe)],cwd=temp,capture_output=True,text=True)
            self.assertEqual(run.returncode,0,run.stdout+run.stderr)
            self.assertIn('all cases passed',run.stdout)

if __name__ == '__main__':
    unittest.main()
