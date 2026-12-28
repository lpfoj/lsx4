"""Source guardrails; numerical correctness is checked by the ARM64 differential runner."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Ps5ScalarFmaNativeContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (ROOT / 'src/executor/dynamic_translation/retiring_execution_core.cpp').read_text(encoding='utf-8')

    def test_admission_matches_decoder_vector_class(self):
        start = self.source.index('const auto is_native_scalar_fma =')
        predicate = self.source[start:self.source.index('\n#endif', start)]
        self.assertIn('!ir.can_execute_vector', predicate)
        self.assertNotIn('!ir.can_execute_scalar_float', predicate)
        self.assertEqual(predicate.count('case X86_MNEMONIC_'), 24)
        self.assertIn('#if defined(LSX4_NATIVE_SIMD_EXTENDED)', self.source[start-55:start])

    def test_native_preserves_destination_and_only_evaluates_scalar_lane(self):
        start = self.source.index('if (is_native_scalar_fma(ir)) {\n                        std::uint32_t destination_width')
        emitter = self.source[start:self.source.index('\n#endif', start)]
        self.assertIn('code->fmadd(', emitter)
        self.assertNotIn('code->fmla(', emitter)
        self.assertNotIn('code->fmls(', emitter)
        self.assertIn('code->ins(code->v0.s4[0], code->v6.s4[0])', emitter)
        self.assertIn('code->ins(code->v0.d2[0], code->v6.d2[0])', emitter)

    def test_semantic_fix_preserves_ps4_route(self):
        self.assertIn('''#if defined(LSX4_PS5_DESKTOP_PATH)
            result = transaction.control; // VEX FMA3 keeps the destination's upper XMM lanes.
#else
            result = lhs;
#endif''', self.source)

    def test_device_differential_is_bounded_and_uses_admitted_memory(self):
        start = self.source.index('const char* executor_lsx4_ps5_scalar_fma_selftest(')
        test = self.source[start:self.source.index('\n#endif', start)]
        for expected in ('scratch_size < 0x4000', 'blocks * 64', '+ 0x3ff0',
                         'LocalJitTier::Tier0, LocalJitTier::Tier1',
                         'std::memcmp(&expected, &semantic', 'std::memcmp(&expected, &native',
                         'g_jit_native_simd_fast_instructions.load() != fast + 1',
                         'g_jit_native_simd_semantic_instructions.load() != slow'):
            self.assertIn(expected, test)
        self.assertNotIn('runtime_reset', test)


if __name__ == '__main__':
    unittest.main()
