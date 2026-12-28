from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "android-app/app/src/main/java/app/lsx4/android/MainActivity.java"


def test_vivo_cross_process_handoff_avoids_clear_task_race():
    source = SOURCE.read_text(encoding="utf-8")
    helper = source[source.index("static int crossProcessTaskFlags()") :]
    helper = helper[: helper.index("\n    }") + 6]

    assert '"vivo".equalsIgnoreCase(Build.MANUFACTURER)' in helper
    assert "flags |= Intent.FLAG_ACTIVITY_CLEAR_TASK" in helper
    base = source[
        source.index("CROSS_PROCESS_TASK_BASE_FLAGS") :
        source.index("private static final long PROCESS_HANDOFF_GRACE_MS")
    ]
    assert "Intent.FLAG_ACTIVITY_CLEAR_TASK" not in base
    assert source.count("addFlags(crossProcessTaskFlags())") == 2
    launcher = (ROOT / "android-app/app/src/main/java/app/lsx4/android/LauncherUi.java").read_text(
        encoding="utf-8"
    )
    assert "addFlags(MainActivity.crossProcessTaskFlags())" in launcher
