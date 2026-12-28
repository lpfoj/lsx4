"""Check local UI contracts and the contents of a store APK/AAB, without Git."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
UI_CLASSES = (
    "LauncherUi", "PlayStationHomeView", "ThemePickerView", "ThemeParticleGlyph",
    "SkinSpec", "SkinLayoutPolicy", "SkinRenderer", "SkinIconRenderer", "UiSkin", "GoldFeatures",
    "GoldWelcomeDialog", "GoldWelcomePolicy", "GoldSupportRequest",
    "ThemeAudioProcessor", "ThemeMusicCache", "SkinLaunchRenderer", "LaunchTitle",
    "GlassMenu", "MenuSectionLayout", "GameCacheBrowser", "PublicGameReport",
    "Ps5PlatformSettings", "SettingsActivity", "Lsx4Application", "WebLink", "ArchiveDecoder", "DriverArchive",
)
RUNTIME_LIBRARIES = (
    "liblsx4_executor_android.so", "liblsx4_executor_ps5_android.so",
    "libFEXCore.so", "liblsx4_fex2608_context_bridge.so", "liblsx4_fex_backend_v3.so",
    "libc++_shared.so", "libswanstation_libretro_android.so", "libadrenotools.so",
    "libhook_impl.so", "libmain_hook.so",
    "liblsx_runtime_bridge.so", "liblsx_device_info.so",
)
SOURCE_TESTS = (
    "tests.test_android_skin_catalog_contract",
    "tests.test_android_gold_hidden_execution",
    "tests.test_android_gold_edition_execution",
    "tests.test_android_gold_welcome_contract",
    "tests.test_android_gold_promotion_contract",
    "tests.test_vulkan_driver_import_contract",
    "tests.test_vulkan_import_hardware_execution",
    "tests.test_vulkan_import_concurrency_execution",
    "tests.test_android_frozen_host_isa",
    "tests.test_ps4_stack_address_safety_execution",
    "tests.test_videoout_wsi_ownership_execution",
    "tests.test_pm4_parked_completion_publication_execution",
    "tests.test_vulkan_empty_dynamic_state_execution",
    "tests.test_gpu_probe_active_attachment_execution",
    "tests.test_compute_input_probe_execution",
    "tests.test_texture_array_slice_execution",
    "tests.test_gpu_idle_completion_publication_execution",
    "tests.test_android_public_report_contract", "tests.test_android_home_menu_contract",
    "tests.test_android_menu_sections_contract", "tests.test_android_library_sort_search_contract",
    "tests.test_android_library_gesture_contract", "tests.test_android_game_profile_settings_contract",
    "tests.test_android_release_version_contract", "tests.test_android_ui_recovery_contract",
    "tests.test_android_runtime_user_directory_execution",
    "tests.test_android_web_link_execution",
    "tests.test_android_runtime_lifecycle_contract",
    "tests.test_android_ps5_terminal_exit_execution",
    "tests.test_android_native_exit_trace_execution",
    "tests.test_android_index_diagnostic_execution",
    "tests.test_release_workspace_guard",
    "tests.test_android_native_candidate_proof",
    "tests.test_ps5_resident_build_profile",
    "tests.test_ps5_gameplay_preset_execution",
    "tests.test_ps5_title_diagnostic_scope_execution",
    "tests.test_ps5_sons_fullscreen_caller_execution",
    "tests.test_ps5_frame_resource_budget_execution",
    "tests.test_ps5_platform_settings_execution",
    "tests.test_android_settings_tabs_contract",
    "tests.test_android_community_presentation_contract",
    "tests.test_android_firebase_contract",
    "tests.test_android_sdk_dependency_contract",
    "tests.test_android_orientation_contract",
    "tests.test_automatic_graphics_execution",
)
CATALOG_PATH = "res/raw/compatibility_catalog.json"
ARCHIVE_CLASSES = (
    "Lorg/apache/commons/compress/archivers/sevenz/SevenZFile;",
    "Lorg/tukaani/xz/LZMAInputStream;", "Lorg/tukaani/xz/LZMA2InputStream;",
    "Lorg/tukaani/xz/ArrayCache;",
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def dex_classes(data):
    """Read class_defs, not string occurrences that may only reference a class."""
    if len(data) < 112 or not re.fullmatch(rb"dex\n[0-9]{3}\x00", data[:8]):
        raise ValueError("Invalid DEX header")

    def uint(offset):
        if offset < 0 or offset + 4 > len(data):
            raise ValueError("DEX offset out of bounds")
        return struct.unpack_from("<I", data, offset)[0]

    if uint(32) != len(data) or uint(40) != 0x12345678:
        raise ValueError("Invalid DEX size or byte order")

    def table(header, stride):
        count, offset = uint(header), uint(header + 4)
        if offset > len(data) or count > (len(data) - offset) // stride:
            raise ValueError("DEX table out of bounds")
        return count, offset

    string_count, strings = table(56, 4)
    type_count, types = table(64, 4)
    class_count, classes = table(96, 32)
    result = set()
    for index in range(class_count):
        type_index = uint(classes + index * 32)
        if type_index >= type_count:
            raise ValueError("Invalid DEX class index")
        string_index = uint(types + type_index * 4)
        if string_index >= string_count:
            raise ValueError("Invalid DEX type index")
        offset = uint(strings + string_index * 4)
        for _ in range(5):
            if offset >= len(data):
                raise ValueError("Truncated DEX string length")
            byte = data[offset]
            offset += 1
            if not byte & 0x80:
                break
        else:
            raise ValueError("Invalid DEX string length")
        end = data.find(b"\x00", offset)
        if end < 0:
            raise ValueError("Unterminated DEX descriptor")
        result.add(data[offset:end].decode("utf-8"))
    return result


def check_catalog(data):
    games = json.loads(data)["games"]
    identities = {(game["platform"], game["title"].strip().casefold()) for game in games}
    if len(identities) != len(games) or len(identities) < 104:
        raise ValueError("Compatibility catalog lost titles or contains duplicates")
    return len(identities)


def catalog_resource_path(resources):
    matches = [block for block in re.split(r"(?m)^\s*resource ", resources)
               if re.match(r"0x[0-9a-fA-F]+ raw/compatibility_catalog\s", block)]
    paths = set(re.findall(r"\(file\)\s+(res/[^\s]+)", matches[0])) if len(matches) == 1 else set()
    if len(paths) != 1:
        raise ValueError("Cannot resolve the actual raw/compatibility_catalog resource")
    path = paths.pop()
    if ".." in Path(path).parts or "\\" in path:
        raise ValueError("Invalid catalog resource path")
    return path


def inspect_artifact(path, standalone=False, aapt2=None):
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(set(names)) != len(names):
            raise ValueError("Duplicate package entries")
        prefix = "base/" if "base/manifest/AndroidManifest.xml" in names else ""
        dex_pattern = prefix + ("dex/" if prefix else "") + r"classes(?:[0-9]+)?\.dex"
        classes = set()
        dex_files = [name for name in names if re.fullmatch(dex_pattern, name)]
        if not dex_files:
            raise ValueError("No DEX payload in package")
        for name in dex_files:
            classes.update(dex_classes(archive.read(name)))
        missing = [name for name in UI_CLASSES if "Lapp/lsx4/android/" + name + ";" not in classes]
        if missing:
            raise ValueError("Missing defined UI classes: " + ", ".join(missing))
        missing_archive = sorted(set(ARCHIVE_CLASSES) - classes)
        if missing_archive:
            raise ValueError("Missing archive decoder classes: " + ", ".join(missing_archive))
        if standalone:
            manifest = archive.read(prefix + "manifest/AndroidManifest.xml" if prefix
                                    else "AndroidManifest.xml")
            licensing_permission = "com.android.vending.CHECK_LICENSE"
            if (any(name.startswith("Lcom/pairip/") for name in classes)
                    or licensing_permission.encode() in manifest
                    or licensing_permission.encode("utf-16le") in manifest):
                raise ValueError("Standalone APK contains Play-injected licensing protection")
        catalog_path = prefix + CATALOG_PATH
        if catalog_path not in names and not prefix and "resources.arsc" in names:
            if aapt2 is None:
                sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
                candidates = list((Path(sdk) / "build-tools").glob("*/aapt2.exe")) if sdk else []
                aapt2 = max(candidates, key=lambda p: tuple(map(int, re.findall(r"\d+", p.parent.name)))) if candidates else None
            if aapt2 is None:
                raise ValueError("SDK aapt2 is required to resolve optimized APK resources")
            result = subprocess.run([str(aapt2), "dump", "resources", str(path)],
                                    check=True, capture_output=True, text=True,
                                    encoding="utf-8", errors="replace")
            catalog_path = catalog_resource_path(result.stdout)
        count = check_catalog(archive.read(catalog_path))
        libraries = {}
        for name in RUNTIME_LIBRARIES:
            data = archive.read(prefix + "lib/arm64-v8a/" + name)
            if not data:
                raise ValueError("Empty runtime library: " + name)
            libraries[name] = digest(data)
    return {"artifact": str(path.resolve()), "sha256": digest(path.read_bytes()),
            "defined_ui_classes": list(UI_CLASSES), "archive_decoder_classes": list(ARCHIVE_CLASSES),
            "catalog_entries": count,
            "catalog_resource": catalog_path,
            "runtime_sha256": libraries}


def compare_runtime(reference, libraries):
    """Allow an older UI as reference, but never an older or missing game core."""
    with zipfile.ZipFile(reference) as archive:
        prefix = "base/" if "base/manifest/AndroidManifest.xml" in archive.namelist() else ""
        for name, expected in libraries.items():
            actual = digest(archive.read(prefix + "lib/arm64-v8a/" + name))
            if actual != expected:
                raise ValueError("Gameplay payload differs from reference: " + name)


def check_source(root):
    java = root / "android-app/app/src/main/java/app/lsx4/android"
    for name in UI_CLASSES:
        if not (java / (name + ".java")).is_file():
            raise ValueError("Missing UI source: " + name)
    catalog = root / "android-app/app/src/main" / CATALOG_PATH
    count = check_catalog(catalog.read_bytes())
    subprocess.run([sys.executable, "-m", "unittest", *SOURCE_TESTS], cwd=root, check=True)
    files = sorted(java.glob("*.java"))
    files.extend(sorted((root / "android-app/app/src/main/res").rglob("*.xml")))
    files.extend(sorted(path for path in (root / "android-app/app/src/gold/res").rglob("*") if path.is_file()))
    files.extend([catalog, root / "android-app/app/src/main/AndroidManifest.xml",
                  root / "android-app/app/build.gradle"])
    return {"source_root": str(root.resolve()), "catalog_entries": count,
            "source_sha256": {path.relative_to(root).as_posix(): digest(path.read_bytes())
                              for path in files}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", action="store_true")
    parser.add_argument("--source-root", type=Path, default=ROOT)
    parser.add_argument("--artifact", type=Path)
    parser.add_argument("--aapt2", type=Path)
    parser.add_argument("--standalone", action="store_true",
                        help="Reject Play-injected licensing in a locally built test APK")
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if not args.source and not args.artifact:
        parser.error("Select --source or --artifact")
    if args.reference and not args.artifact:
        parser.error("--reference requires --artifact")
    if args.standalone and not args.artifact:
        parser.error("--standalone requires --artifact")
    try:
        report = {}
        if args.source:
            report["source"] = check_source(args.source_root)
        if args.artifact:
            report["package"] = inspect_artifact(args.artifact, standalone=args.standalone,
                                                aapt2=args.aapt2)
            report["package"]["standalone_licensing_check"] = args.standalone
            if args.reference:
                compare_runtime(args.reference, report["package"]["runtime_sha256"])
                report["package"]["identical_gameplay_reference"] = str(args.reference.resolve())
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print("Android release integrity PASS" + (": " + str(args.report) if args.report else ""))
        return 0
    except (ValueError, KeyError, OSError, zipfile.BadZipFile, subprocess.CalledProcessError) as error:
        print("Android release integrity FAILED: " + str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
