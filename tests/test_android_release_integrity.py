from pathlib import Path
import json
import struct
import tempfile
import unittest
import zipfile

from tools import check_android_release_integrity as guard


def dex_fixture(descriptors, defined=None):
    count = len(descriptors)
    defined = list(range(count)) if defined is None else defined
    strings, types, classes = 112, 112 + count * 4, 112 + count * 8
    data = bytearray(classes + len(defined) * 32)
    data[:8] = b"dex\n035\x00"
    struct.pack_into("<I", data, 40, 0x12345678)
    for header, size, offset in ((56, count, strings), (64, count, types),
                                 (96, len(defined), classes)):
        struct.pack_into("<II", data, header, size, offset)
    for index, descriptor in enumerate(descriptors):
        struct.pack_into("<I", data, strings + index * 4, len(data))
        struct.pack_into("<I", data, types + index * 4, index)
        data.extend(bytes([len(descriptor)]) + descriptor.encode() + b"\x00")
    for index, type_index in enumerate(defined):
        struct.pack_into("<I", data, classes + index * 32, type_index)
    struct.pack_into("<I", data, 32, len(data))
    return bytes(data)


def package_fixture(path, *, aab=False, missing_class=None, count=104, missing_lib=None,
                    library=b"core", missing_archive_class=None, play_protection=None):
    prefix = "base/" if aab else ""
    descriptors = ["Lapp/lsx4/android/" + name + ";" for name in guard.UI_CLASSES if name != missing_class]
    descriptors += [name for name in guard.ARCHIVE_CLASSES if name != missing_archive_class]
    if play_protection == "class":
        descriptors.append("Lcom/pairip/licensecheck/LicenseClient;")
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(prefix + ("manifest/" if aab else "") + "AndroidManifest.xml",
                         "com.android.vending.CHECK_LICENSE".encode("utf-16le")
                         if play_protection == "permission" else b"manifest")
        archive.writestr(prefix + ("dex/" if aab else "") + "classes.dex", dex_fixture(descriptors))
        archive.writestr(prefix + guard.CATALOG_PATH, json.dumps({"games": [
            {"platform": "PS4", "title": str(index)} for index in range(count)]}))
        for name in guard.RUNTIME_LIBRARIES:
            if name != missing_lib:
                archive.writestr(prefix + "lib/arm64-v8a/" + name, library)


class AndroidReleaseIntegrity(unittest.TestCase):
    def test_optimized_catalog_resolves_by_actual_resource_identity(self):
        resources = """resource 0x7f030000 raw/compatibility_catalog
          () (file) res/FY.json
        resource 0x7f030001 raw/compatibility_performance
          () (file) res/h-.json
        """
        self.assertEqual("res/FY.json", guard.catalog_resource_path(resources))
        for invalid in ("", resources.replace("raw/compatibility_catalog", "raw/other"),
                        resources + resources, resources.replace("res/FY.json", "res/../FY.json")):
            with self.assertRaises(ValueError):
                guard.catalog_resource_path(invalid)

    def test_dex_references_are_not_definitions(self):
        data = dex_fixture(["Lapp/lsx4/android/ThemePickerView;", "Lsome/Other;"], [1])
        self.assertEqual({"Lsome/Other;"}, guard.dex_classes(data))

    def test_invalid_dex_bounds_fail_closed(self):
        for data in (b"", dex_fixture(["Ltest;"])[:-1]):
            with self.assertRaises(ValueError):
                guard.dex_classes(data)
        data = bytearray(dex_fixture(["Ltest;"]))
        struct.pack_into("<I", data, 100, len(data))
        with self.assertRaises(ValueError):
            guard.dex_classes(data)

    def test_apk_and_aab_are_both_checked(self):
        with tempfile.TemporaryDirectory() as folder:
            for aab in (False, True):
                path = Path(folder) / ("test.aab" if aab else "test.apk")
                package_fixture(path, aab=aab)
                result = guard.inspect_artifact(path)
                self.assertEqual(104, result["catalog_entries"])
                self.assertEqual(12, len(result["runtime_sha256"]))

    def test_standalone_apk_cannot_reuse_play_protected_download(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.apk"
            package_fixture(path)
            guard.inspect_artifact(path, standalone=True)
            for protection in ("class", "permission"):
                package_fixture(path, play_protection=protection)
                guard.inspect_artifact(path)
                with self.assertRaisesRegex(ValueError, "Play-injected licensing"):
                    guard.inspect_artifact(path, standalone=True)

    def test_empty_diagnostic_or_import_bridge_library_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.apk"
            package_fixture(path, library=b"")
            with self.assertRaisesRegex(ValueError, "Empty runtime library"):
                guard.inspect_artifact(path)
            for library in ("liblsx_device_info.so", "liblsx_runtime_bridge.so"):
                package_fixture(path, missing_lib=library)
                with self.assertRaises(KeyError):
                    guard.inspect_artifact(path)

    def test_missing_modern_ui_and_old_catalog_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.aab"
            package_fixture(path, aab=True, missing_class="ThemePickerView")
            with self.assertRaisesRegex(ValueError, "ThemePickerView"):
                guard.inspect_artifact(path)
            package_fixture(path, aab=True, count=76)
            with self.assertRaisesRegex(ValueError, "catalog"):
                guard.inspect_artifact(path)

    def test_missing_core_and_runtime_change_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.apk"
            reference = Path(folder) / "previous.aab"
            package_fixture(path, missing_lib=guard.RUNTIME_LIBRARIES[1])
            with self.assertRaises(KeyError):
                guard.inspect_artifact(path)
            package_fixture(path)
            libraries = guard.inspect_artifact(path)["runtime_sha256"]
            package_fixture(reference, aab=True)
            guard.compare_runtime(reference, libraries)
            package_fixture(reference, aab=True, library=b"other")
            with self.assertRaisesRegex(ValueError, "Gameplay payload differs"):
                guard.compare_runtime(reference, libraries)

    def test_missing_xz_dependency_is_rejected_before_publication(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.apk"
            for missing in guard.ARCHIVE_CLASSES:
                package_fixture(path, missing_archive_class=missing)
                with self.assertRaisesRegex(ValueError, "Missing archive decoder classes"):
                    guard.inspect_artifact(path)

    def test_store_build_hooks_check_source_and_final_payload(self):
        gradle = (guard.ROOT / "android-app/app/build.gradle").read_text(encoding="utf-8")
        self.assertIn('tasks.register("verifyStoreUiContract", Exec)', gradle)
        self.assertIn('task.dependsOn(verifyStoreUiContract)', gradle)
        self.assertIn('task.name == "preReleaseBuild"', gradle)
        self.assertIn('task.name == "bundleRelease"', gradle)
        self.assertIn('verifyStoreUiArtifact(it)', gradle)
        self.assertIn('"--artifact", artifact.absolutePath', gradle)


if __name__ == "__main__":
    unittest.main()
