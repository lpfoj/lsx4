from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from tools.check_android_host_isa import check

ROOT = Path(__file__).resolve().parents[1]
NDK = Path('C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/29.0.14206865')


class AndroidHostIsa(unittest.TestCase):
    def test_recipe_guard_rejects_old_or_overridden_cpu(self):
        base = 'clang++ --target=aarch64-none-linux-android26 -march=armv8.2-a '
        def row(flags):return [{'file':'zlib.cpp','command':base+flags}]
        self.assertEqual(1, check(row('-march=armv8-a -moutline-atomics')))
        for flags in ('', '-march=armv8-a', '-march=armv8-a -moutline-atomics -mcpu=cortex-a76',
                      '-moutline-atomics -march=armv8-a+lse',
                      '-march=armv8-a -moutline-atomics -mno-outline-atomics',
                      '-march=armv8-a -moutline-atomics -target-feature +lse'):
            with self.assertRaises(ValueError): check(row(flags))
        with self.assertRaises(ValueError):check([])

    def test_real_ndk_lse_constructor_regression_and_baseline_fix(self):
        compiler = NDK/'toolchains/llvm/prebuilt/windows-x86_64/bin/clang++.exe'
        if not compiler.is_file():self.skipTest('Android NDK required')
        cmake = (ROOT/'CMakeLists.txt').read_text()
        self.assertIn('$<$<COMPILE_LANGUAGE:C,CXX>:-march=armv8-a>', cmake)
        self.assertIn('$<$<COMPILE_LANGUAGE:C,CXX>:-moutline-atomics>', cmake)
        with tempfile.TemporaryDirectory(prefix='lsx4-host-isa-') as temp:
            folder=Path(temp);unit=folder/'atomic.cpp'
            unit.write_text('#include <atomic>\nstd::atomic<unsigned> refs;\n'
                            '__attribute__((constructor)) void startup(){refs.fetch_add(1,std::memory_order_relaxed);}\n')
            for name,flags in [('old',[]),('fixed',['-march=armv8-a','-moutline-atomics'])]:
                assembly=folder/(name+'.s')
                subprocess.run([str(compiler),'--target=aarch64-none-linux-android26',
                                '-march=armv8.2-a',*flags,'-O3','-fPIC','-S',str(unit),'-o',str(assembly)],
                               check=True,capture_output=True)
                text=assembly.read_text()
                raw_lse=bool(re.search(r'^\s+ldadd\w*\s',text,re.M))
                self.assertEqual(name=='old',raw_lse)
                if name=='fixed':self.assertIn('__aarch64_ldadd4_relax',text)


if __name__ == '__main__':unittest.main()
