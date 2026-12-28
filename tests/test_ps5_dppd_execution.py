"""Real hardware SSE4.1 oracle, not a duplicate arithmetic implementation."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from tests.test_ps4_shader_mbcnt_execution import compiler_command

ROOT=Path(__file__).resolve().parents[1]

class Dppd(unittest.TestCase):
    def test_actual_x86_oracle(self):
        compiler, env, msvc=compiler_command()
        with tempfile.TemporaryDirectory(prefix='lsx4-dppd-') as d:
            exe=Path(d)/'oracle.exe'
            records=Path(os.environ.get('LSX4_DPPD_ORACLE_OUT',str(Path(d)/'oracle.bin')))
            args=([f'/I{ROOT / "src"}',str(ROOT/'tests/ps5_dppd_oracle.cpp'),f'/Fe:{exe}'] if msvc else
                  ['-msse4.1','-I',str(ROOT/'src'),str(ROOT/'tests/ps5_dppd_oracle.cpp'),'-o',str(exe)])
            r=subprocess.run(compiler+args,cwd=d,env=env,capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stdout+r.stderr)
            r=subprocess.run([str(exe),str(records)],capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stdout+r.stderr)
            self.assertIn('cases=49152 failures=0',r.stdout)

    def test_ps5_scoped_exact_width_admission(self):
        core=(ROOT/'src/executor/dynamic_translation/retiring_execution_core.cpp').read_text()
        self.assertEqual(core.count('#if defined(LSX4_PS5_DESKTOP_PATH)\n    case X86_MNEMONIC_DPPD:'),2)
        self.assertIn('ir.operands[0].size == 128 && ir.operands[right].size == 128',core)
        self.assertIn('DotProductDoublePrecision(\n                    out, left, right, imm, bytes, state.mxcsr)',core)

if __name__=='__main__':unittest.main()
