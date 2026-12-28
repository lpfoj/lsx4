"""Use an isolated official Windows SDK for host tests, no machine changes.

The system SDK vanished during parity work. This adapter supplies only headers
and libraries from the pinned Microsoft NuGet packages to the existing compiler
helper. It does not replace assertions, production code or any test body.
"""
from pathlib import Path
import os
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SDK = Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-host-sdk-20261030/c')
TEMP_ROOT=os.environ.get('LSX4_HOST_TEST_TEMP_ROOT')
if TEMP_ROOT:
    TEMP_ROOT=Path(TEMP_ROOT)
    assert TEMP_ROOT.is_absolute() and TEMP_ROOT.is_dir()
    tempfile.tempdir=str(TEMP_ROOT)
sys.path[:0] = [str(ROOT), str(ROOT / 'tests')]
import test_ps4_shader_mbcnt_execution as support

original = support.compiler_command


def compiler_command():
    command, environment, msvc = original()
    if not msvc:
        return command, environment, msvc
    existing = environment.get('INCLUDE', '').split(';')
    if any((Path(p) / 'stdlib.h').is_file() for p in existing if p):
        return command, environment, msvc
    includes = [SDK / 'Include/10.0.26100.0' / name for name in ('ucrt', 'shared', 'um')]
    libraries = [SDK / name / 'x64' for name in ('ucrt', 'um')]
    assert (includes[0] / 'stdlib.h').is_file()
    assert (includes[2] / 'Windows.h').is_file()
    assert (libraries[0] / 'libucrt.lib').is_file()
    assert (libraries[1] / 'kernel32.lib').is_file()
    assert all(p.is_dir() for p in includes + libraries)
    environment = environment.copy()
    environment['INCLUDE'] = ';'.join(existing + [str(p) for p in includes])
    environment['LIB'] = ';'.join([environment.get('LIB', '')] + [str(p) for p in libraries])
    return command, environment, msvc


support.compiler_command = compiler_command

sys.modules['tests.test_ps4_shader_mbcnt_execution'] = support

if __name__ == '__main__':
    unittest.main(module=None, argv=[sys.argv[0], *sys.argv[1:]])
