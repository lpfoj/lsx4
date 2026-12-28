import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
ADDRESS_SPACE = (ROOT / "funnel-arm/src/core/address_space.cpp").read_text(
    encoding="utf-8"
)


class AndroidPs4SparseVaContractTests(unittest.TestCase):
    def test_sparse_engine_heaps_are_canonical_and_owned(self):
        self.assertIn(
            "static constexpr u64 AndroidProbeUserSize = 16_GB;",
            ADDRESS_SPACE,
        )
        self.assertIn(
            "static constexpr VAddr AndroidProbeSecondaryUserMin = 0x2000000000ULL;",
            ADDRESS_SPACE,
        )
        self.assertIn(
            "static constexpr VAddr AndroidProbeTertiaryUserMin = 0x3000000000ULL;",
            ADDRESS_SPACE,
        )
        self.assertIn(
            "static constexpr VAddr AndroidProbeMidUserMin = 0x4000000000ULL;",
            ADDRESS_SPACE,
        )
        self.assertIn(
            "ReserveAndroidCanonicalRegion(\n            AndroidProbeSecondaryUserMin, android_secondary_user_size)",
            ADDRESS_SPACE,
        )
        self.assertIn(
            "ReserveAndroidCanonicalRegion(\n            AndroidProbeTertiaryUserMin, android_tertiary_user_size)",
            ADDRESS_SPACE,
        )
        self.assertIn(
            "ReserveAndroidCanonicalRegion(AndroidProbeMidUserMin, android_mid_user_size)",
            ADDRESS_SPACE,
        )
        self.assertIn("secondary_user_addr + android_secondary_user_size", ADDRESS_SPACE)
        self.assertIn("tertiary_user_addr + android_tertiary_user_size", ADDRESS_SPACE)
        self.assertIn(
            "m_free_regions.insert({mid_user_addr, mid_user_addr + android_mid_user_size})",
            ADDRESS_SPACE,
        )

    def test_optional_sparse_window_does_not_disable_core_ps4_layout(self):
        self.assertIn("if (android_secondary_user_base)", ADDRESS_SPACE)
        self.assertIn("android_secondary_user_size = 0;", ADDRESS_SPACE)
        self.assertIn("if (android_tertiary_user_base)", ADDRESS_SPACE)
        self.assertIn("android_tertiary_user_size = 0;", ADDRESS_SPACE)
        self.assertIn("if (android_mid_user_base)", ADDRESS_SPACE)
        self.assertIn("android_mid_user_size = 0;", ADDRESS_SPACE)
        self.assertNotIn("MAP_FIXED | MAP_ANONYMOUS | MAP_NORESERVE", ADDRESS_SPACE)

    def test_primary_extension_retains_legacy_fallback_and_exact_ownership(self):
        self.assertIn("static constexpr u64 AndroidProbeLegacyUserSize = 8_GB;", ADDRESS_SPACE)
        self.assertIn("user_base = ReserveAndroidPrimaryUserRegion(user_size);", ADDRESS_SPACE)
        self.assertIn("system_managed_size + system_reserved_size + user_size,", ADDRESS_SPACE)
        self.assertIn("MAP_NORESERVE | MAP_FIXED_NOREPLACE", ADDRESS_SPACE)
        self.assertIn("RangeIsContained(0x1200000000ULL, 0x14000000ULL", ADDRESS_SPACE)
        self.assertIn("USER_MIN + AndroidProbeUserSize <= AndroidProbeSecondaryUserMin", ADDRESS_SPACE)

    def test_execute_primary_reservation_success_collision_and_failure(self):
        import subprocess
        import tempfile
        from test_ps4_shader_mbcnt_execution import compiler_command

        function = ADDRESS_SPACE.split("static u8* ReserveAndroidPrimaryUserRegion(", 1)[1].split(
            "\n#endif", 1)[0]
        source = r'''
#include <cassert>
#include <cstdint>
using u8 = uint8_t;
using u64 = uint64_t;
constexpr u64 USER_MIN = 0x1000000000ULL;
constexpr u64 AndroidProbeUserSize = 16ULL << 30;
constexpr u64 AndroidProbeLegacyUserSize = 8ULL << 30;
static int mode, calls;
static u8* ReserveAndroidCanonicalRegion(u64 base, u64 size) {
    assert(base == USER_MIN);
    ++calls;
    assert(size == (calls == 1 ? AndroidProbeUserSize : AndroidProbeLegacyUserSize));
    if (mode == 0 || (mode == 1 && calls == 2)) return reinterpret_cast<u8*>(base);
    return nullptr;
}
static u8* ReserveAndroidPrimaryUserRegion(''' + function + r'''
int main() {
    u64 owned = 0;
    mode = 0; calls = 0;
    assert(ReserveAndroidPrimaryUserRegion(owned) == reinterpret_cast<u8*>(USER_MIN));
    assert(calls == 1 && owned == AndroidProbeUserSize);
    mode = 1; calls = 0;
    assert(ReserveAndroidPrimaryUserRegion(owned) == reinterpret_cast<u8*>(USER_MIN));
    assert(calls == 2 && owned == AndroidProbeLegacyUserSize);
    mode = 2; calls = 0;
    assert(ReserveAndroidPrimaryUserRegion(owned) == nullptr);
    assert(calls == 2 && owned == AndroidProbeLegacyUserSize);
}
'''
        compiler, env, msvc = compiler_command()
        with tempfile.TemporaryDirectory(prefix="lsx4-primary-va-") as directory:
            cpp = pathlib.Path(directory) / "test.cpp"
            exe = pathlib.Path(directory) / "test.exe"
            cpp.write_text(source)
            options = [str(cpp), f"/Fe:{exe}"] if msvc else [str(cpp), "-o", str(exe)]
            subprocess.run(compiler + options, cwd=directory, env=env, check=True,
                           capture_output=True, text=True)
            subprocess.run([str(exe)], check=True, capture_output=True, text=True)


if __name__ == "__main__":
    unittest.main()
