import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
STUBS = (ROOT / "funnel-arm/src/core/aerolib/stubs.cpp").read_text(encoding="utf-8")
TIME = (ROOT / "funnel-arm/src/core/libraries/kernel/time.cpp").read_text(encoding="utf-8")
PAGE = (ROOT / "funnel-arm/src/core/libraries/kernel/guest_time_page.h").read_text(
    encoding="utf-8"
)


class GuestInlineTimeStubContractTests(unittest.TestCase):
    def emitter(self):
        return STUBS.split("static void EmitGuestInlineTimePrefix", 1)[1].split(
            "u64 GetAndroidX64HleStub(", 1
        )[0]

    def test_page_layout_offsets_are_the_stub_contract(self):
        for name, offset in (
            ("ReadyOffset", "0x00"),
            ("InitialPtcOffset", "0x08"),
            ("UsFactorOffset", "0x10"),
            ("RealtimeOriginUsOffset", "0x18"),
            ("RealtimeProcessOriginUsOffset", "0x20"),
            ("TscShiftOffset", "0x28"),
            ("TscFrequencyOffset", "0x30"),
        ):
            self.assertIn(f"{name} = {offset};", PAGE)
            self.assertIn(f"== {name});", PAGE)

    def test_only_exact_supported_imports_get_an_inline_prefix(self):
        classifier = STUBS.split("static GuestInlineTimeKind ClassifyGuestInlineTime(const std::string_view name,", 1)[1]
        classifier = classifier.split("static bool GuestInlineTimeEnabled", 1)[0]
        self.assertIn("GuestInlineTimeKindForNative(native_function)", classifier)
        self.assertIn("name.substr(0, name.find('#'))", classifier)
        for target in (
            "n88vx3C5nW8",
            "sceKernelGetProcessTime\"",
            "4J2sUJmuHZQ",
            "sceKernelGetProcessTimeCounter\"",
            "fgxnMeTNUtY",
            "sceKernelReadTsc",
            "-2IRUCO--PM",
            "sceKernelGetProcessTimeCounterFrequency",
            "BNowx2l588E",
            "sceKernelGetTscFrequency",
            "1j3S3n-tTW4",
        ):
            self.assertIn(target, classifier)
        for target in ("EotR8a3ASf4", "aI+OeCz8xrQ", "Q3VBxCXhUHs", "8zTFvBIAIN8"):
            self.assertIn(target, classifier)
        for forbidden in ("clock_gettime", "usleep", "nanosleep", "mutex", "memmove"):
            self.assertNotRegex(classifier, rf'nid\s*==\s*"{re.escape(forbidden)}"')

    def test_prefix_is_fex_only_and_has_a_marker_rollback(self):
        gate = STUBS.split("static bool GuestInlineTimeEnabled", 1)[1].split("};", 1)[0]
        self.assertIn("!ExecutorJitActiveForStubGeneration()", gate)
        self.assertIn("lsx4-home/run-disable-guest-inline-time", gate)
        hook = STUBS.split("const auto inline_time_kind = ClassifyGuestInlineTime(name, native_function);", 1)[1]
        hook = hook.split("const std::size_t inline_body_begin = cursor;", 1)[0]
        self.assertIn("GuestInlineTimeEnabled()", hook)

    def test_fallback_jumps_are_patched_to_the_unchanged_thunk_body(self):
        emitter = self.emitter()

        self.assertIn("emit_jcc_body(0x84)", emitter)
        self.assertIn("emit_jcc_body(0x85)", emitter)
        patch = STUBS.split("for (const std::size_t rel_pos : inline_body_rel_positions)", 1)[1]
        patch = patch.split("const std::size_t emitted_bytes = cursor;", 1)[0]
        self.assertIn("inline_body_begin", patch)

        body = STUBS.split("const std::size_t inline_body_begin = cursor;", 1)[1][:400]
        self.assertIn("code[cursor++] = 0x49;", body)
        self.assertIn("code[cursor++] = 0x89;", body)
        self.assertIn("code[cursor++] = 0xc3;", body)

    def test_gettimeofday_prefix_reproduces_host_formula(self):
        emitter = self.emitter()

        self.assertIn("emit({0x0f, 0x31});", emitter)
        self.assertIn("static_cast<u8>(tsc_shift)", emitter)
        self.assertIn("InitialPtcOffset});", emitter)
        self.assertIn("UsFactorOffset});", emitter)
        self.assertIn("RealtimeOriginUsOffset});", emitter)
        self.assertIn("RealtimeProcessOriginUsOffset});", emitter)

        self.assertIn("0x431BDE82D7B634DB", emitter)
        self.assertIn("emit({0x48, 0xc1, 0xea, 0x12});", emitter)
        self.assertNotIn("0xf7, 0xf", emitter.split("Gettimeofday:", 1)[1].split("break;", 1)[0])

    def test_host_publishes_ready_only_for_identity_clock_policy(self):
        refresh = TIME.split("bool RefreshGuestTimePage()", 1)[1].split("u64 GetGuestTimePageAddress()", 1)[0]
        self.assertIn("policy.force_real_clock_sync != 0", refresh)
        self.assertIn("policy.guest_clock_percent == 100", refresh)
        self.assertIn("Common::CpuCycleSkipDivisor(policy) == 0", refresh)
        self.assertIn("page->ready = ready ? 1 : 0;", refresh)
        self.assertIn("EnsureRealtimeOriginInitialized();", refresh)
        self.assertIn("ComputeFexTscShift()", refresh)

        self.assertLess(refresh.index("page->us_factor = clock->GetUsFactor();"),
                        refresh.index("page->ready = ready ? 1 : 0;"))

    def test_host_gettimeofday_keeps_the_shared_origin_initializer(self):
        fast_path = TIME.split("s32 PS4_SYSV_ABI posix_gettimeofday(", 1)[1].split("#endif", 1)[0]
        self.assertIn("EnsureRealtimeOriginInitialized();", fast_path)
        self.assertNotIn("std::call_once(realtime_origin_once", fast_path)

    def test_tsc_shift_mirrors_fex_small_tsc_scale(self):
        shift = TIME.split("static u32 ComputeFexTscShift()", 1)[1].split("static GuestTimePage::Page* EnsureGuestTimePage", 1)[0]
        self.assertIn("mrs %0, cntfrq_el0", shift)
        self.assertIn("frequency < 1'000'000'000ULL", shift)
        self.assertIn("frequency <<= 1;", shift)


if __name__ == "__main__":
    unittest.main()
