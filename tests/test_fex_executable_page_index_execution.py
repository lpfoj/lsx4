"""Execute the production FEX metadata index's collision/lifetime contracts."""
import subprocess
import tempfile
import unittest
from pathlib import Path
from tests.test_pthread_cond_deadline_execution import compiler_command

ROOT = Path(__file__).resolve().parents[1]
ADAPTER = ROOT / 'build/l65/adapter-source'

class FexExecutablePageIndexTests(unittest.TestCase):
    def test_production_collision_capacity_publication_and_retirement(self):
        command, env, msvc = compiler_command()


        if msvc:
            command = ['/Od' if arg == '/O2' else arg for arg in command]
        with tempfile.TemporaryDirectory(prefix='lsx4-fex-page-index-') as path:
            out = Path(path)
            exe = out / 'registry-tests.exe'
            source = ADAPTER / 'tests/executable_registry_tests.cpp'
            include = ADAPTER / 'src'
            if msvc:
                command += ['/I' + str(include), str(source),
                            '/Fe:' + str(exe), '/Fo:' + str(out / 'registry-tests.obj')]
            else:
                command += ['-I' + str(include), str(source), '-o', str(exe)]
            result = subprocess.run(command, cwd=out, env=env,
                                    capture_output=True, text=True, timeout=180)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(exe)], cwd=out, capture_output=True,
                                    text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('executable_registry_tests: PASS', result.stdout)

if __name__ == '__main__':
    unittest.main()
