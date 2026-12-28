"""Execute the production grid viewport state on a real JVM, without Android or games."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TileGridStateExecutionTest(unittest.TestCase):
    def test_drag_fling_selection_keyboard_and_bounds(self):
        java_home = os.environ.get("JAVA_HOME")
        suffix = ".exe" if os.name == "nt" else ""
        javac = str(Path(java_home) / "bin" / ("javac" + suffix)) if java_home else shutil.which("javac")
        java = str(Path(java_home) / "bin" / ("java" + suffix)) if java_home else shutil.which("java")
        if not javac or not java:
            self.skipTest("A JDK is required for the grid state execution test")
        with tempfile.TemporaryDirectory(prefix="lsx4-grid-contract-") as build:
            subprocess.run([javac, "-d", build,
                            str(ROOT / "android-app/app/src/main/java/app/lsx4/android/TileGridState.java"),
                            str(ROOT / "tests/java/TileGridStateHarness.java")],
                           check=True, capture_output=True, text=True, timeout=30)
            result = subprocess.run([java, "-cp", build, "app.lsx4.android.TileGridStateHarness"],
                                    check=True, capture_output=True, text=True, timeout=30)
            self.assertIn("Tile grid execution checks passed", result.stdout)


if __name__ == "__main__":
    unittest.main()
