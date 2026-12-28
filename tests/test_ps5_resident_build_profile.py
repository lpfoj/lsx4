from pathlib import Path
import unittest
from tools.check_ps5_resident_build_profile import expected, verify

ROOT = Path(__file__).resolve().parents[1]


class ResidentBuildProfile(unittest.TestCase):
    def recipe(self):
        return '\n\n'.join('build CMakeFiles/lsx4_executor_ps5_android.dir/src/executor/ps5_desktop/'
                           + name + '.cpp.o: CXX_COMPILER__lsx4_executor_ps5_android_Release source/'
                           + name + '.cpp\n  DEFINES = ' + ' '.join('-D' + f for f in sorted(flags))
                           + '\n  FLAGS = -march=armv8-a -O3 -g0\n'
                           for name, flags in expected().items())

    def test_all_three_real_compile_groups_preserve_handoff_counts(self):
        groups = expected()
        self.assertEqual({k:len(v) for k,v in groups.items()},
                         dict(runtime_api=14, vulkan_presenter=25, gen5_compute_recompiler=2))
        self.assertEqual(verify(self.recipe()), {k: sorted(v) for k,v in groups.items()})

    def test_source_presence_or_default_cmake_rules_are_not_profile_proof(self):
        for missing in ('LSX4_PS5_OWNED_FLIP_HANDOFF=1', 'LSX4_PS5_INLINE_RASTER_STATE_CACHE=1',
                        'LSX4_PS5_COMPACT_RESOURCE_PLAN=1'):
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                verify(self.recipe().replace('-D'+missing, ''))
        with self.assertRaises(ValueError): verify(self.recipe().replace(' -g0',''))
        with self.assertRaises(ValueError): verify(self.recipe().replace('lsx4_executor_ps5_android','lsx4_executor_android'))

    def test_vendored_translator_and_template_are_native_freeze_inputs(self):
        from tools.build_android_crash_candidate import inputs
        frozen = {p.replace('\\','/'): h for p,h in inputs().items()}
        for path in ('cmake/PS5ResidentParity.cmake',
                     'third_party/gen5_shader_translator/src/cmake_config.h.in',
                     'third_party/gen5_shader_translator/LICENSE-MIT.txt',
                     'third_party/gen5_shader_translator/src/graphics/shader/recompiler/ShaderRecompiler.cpp'):
            self.assertIn(path, frozen)


if __name__ == '__main__': unittest.main()
