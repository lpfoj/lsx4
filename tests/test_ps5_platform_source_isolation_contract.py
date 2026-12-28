"""Check both top-level runtime manifests, beyond the Funnel source-root guard.

These are build-manifest contracts, not runtime playable/performance proof.
The explicitly shared JIT source set is allowed; platform-owned runtimes and
shader compilers must not leak into the opposite library.
"""

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def command_body(source, command, first_argument):
    start = re.search(
        rf"\b{re.escape(command)}\s*\(\s*{re.escape(first_argument)}\b",
        source,
    )
    if start is None:
        raise AssertionError(f"Missing {command}({first_argument})")
    begin = source.index("(", start.start())
    depth = 1
    for index in range(begin + 1, len(source)):
        if source[index] == "(":
            depth += 1
        elif source[index] == ")":
            depth -= 1
            if depth == 0:
                return source[begin + 1:index]
    raise AssertionError("Unbalanced CMake command")


class Ps5PlatformSourceIsolationContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cmake = (ROOT / "CMakeLists.txt").read_text(encoding="utf-8")
        cls.ps4 = command_body(cls.cmake, "add_library", "lsx4_executor_android")
        cls.ps5 = command_body(cls.cmake, "add_library", "lsx4_executor_ps5_android")

    def test_platform_implementations_are_separate(self):
        self.assertIn("${LSX4_NATIVE_CORE_SOURCES}", self.ps4)
        self.assertIn("src/executor/native_runtime_api.cpp", self.ps4)
        self.assertNotIn("ps5_desktop/", self.ps4)
        self.assertNotIn("LSX4_PS5_DESKTOP_SOURCES", self.ps4)
        self.assertNotIn("LSX4_GEN5_RECOMPILER_SOURCES", self.ps4)
        self.assertIn("${LSX4_PS5_DESKTOP_SOURCES}", self.ps5)
        self.assertIn("src/executor/ps5_desktop/runtime_api.cpp", self.ps5)
        self.assertIn("src/executor/ps5_desktop/vulkan_presenter.cpp", self.ps5)
        self.assertNotIn("${LSX4_NATIVE_CORE_SOURCES}", self.ps5)
        self.assertNotIn("src/executor/native_runtime_api.cpp", self.ps5)
        self.assertNotIn("src/executor/fex_hle_integration_seam.cpp", self.ps5)

    def test_gen5_translator_is_ps5_only(self):
        self.assertIn("${LSX4_GEN5_RECOMPILER_SOURCES}", self.ps5)
        self.assertNotIn("${LSX4_GEN5_RECOMPILER_SOURCES}", self.ps4)
        self.assertIn("src/executor/ps5_desktop/gen5_compute_recompiler.cpp", self.ps5)
        self.assertNotIn("gen5_compute_recompiler", self.ps4)

    def test_ps5_defines_are_target_private(self):
        definitions = command_body(
            self.cmake, "target_compile_definitions", "lsx4_executor_ps5_android"
        )
        self.assertIn("PRIVATE", definitions)
        self.assertIn("LSX4_PS5_DESKTOP_PATH=1", definitions)
        self.assertIn("LSX4_NATIVE_SIMD_EXTENDED=1", definitions)
        for command in re.findall(
            r"(?:add_compile_definitions|add_definitions|target_compile_definitions)"
            r"\s*\([^)]*\)", self.cmake, re.DOTALL
        ):
            if "LSX4_PS5_DESKTOP_PATH" in command:
                self.assertIn("target_compile_definitions(lsx4_executor_ps5_android", command)

    def test_shared_jit_is_explicit_not_claimed_fully_isolated(self):
        self.assertIn("${LSX4_JIT_COMMON_SOURCES}", self.ps4)
        self.assertIn("${LSX4_JIT_COMMON_SOURCES}", self.ps5)
        shared = command_body(self.cmake, "set", "LSX4_JIT_COMMON_SOURCES")
        self.assertNotIn("ps5_desktop/", shared)
        self.assertNotIn("native_runtime_api.cpp", shared)


if __name__ == "__main__":
    unittest.main()
