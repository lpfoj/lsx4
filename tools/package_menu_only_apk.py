"""Explicit UI-only APK: preserve an attested baseline's native cores and assets.

This is not a current-tree runtime build. Normal Gradle freshness gates remain
unchanged. Only project DEX, linked menu resources/manifest and the independent
device-info probe may change. Output is verified before it can be installed.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import zipfile


def digest(data):
    return hashlib.sha256(data).hexdigest()


def signature(name):
    return name.startswith("META-INF/") and name.upper().endswith(
        (".SF", ".RSA", ".DSA", ".EC", "MANIFEST.MF"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--baseline-sha256", required=True)
    parser.add_argument("--intermediates", required=True, type=Path)
    parser.add_argument("--probe", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--build-tools", required=True, type=Path)
    parser.add_argument("--java-home", required=True, type=Path)
    parser.add_argument("--keystore", required=True, type=Path)
    args = parser.parse_args()
    assert digest(args.baseline.read_bytes()) == args.baseline_sha256.lower(), "Baseline changed"
    linked_paths = list((args.intermediates / "linked_resources_binary_format/debug").rglob("*.ap_"))
    assert len(linked_paths) == 1, linked_paths
    external_dex = args.intermediates / "dex/debug/mergeExtDexDebug/classes.dex"
    project_dex = sorted((args.intermediates / "dex/debug/mergeProjectDexDebug").rglob("*.dex"))
    assert project_dex, "Build mergeProjectDexDebug first"
    with zipfile.ZipFile(linked_paths[0]) as linked:
        linked_entries = {i.filename: (i, linked.read(i)) for i in linked.infolist()
                          if not i.is_dir()}
    with zipfile.ZipFile(args.baseline) as baseline:
        assert baseline.read("classes.dex") == external_dex.read_bytes(), "External dependencies differ"
        assert "AndroidManifest.xml" in linked_entries and "resources.arsc" in linked_entries
        args.out.mkdir(parents=True, exist_ok=False)
        unsigned = args.out / "gold-menu-unsigned.apk"
        aligned = args.out / "gold-menu-aligned.apk"
        signed = args.out / "gold-menu-device-info.apk"
        with zipfile.ZipFile(unsigned, "x") as candidate:
            for info in baseline.infolist():
                if info.filename == "lib/arm64-v8a/liblsx_device_info.so":
                    continue
                if signature(info.filename) or info.filename.startswith("res/") or info.filename in (
                        "AndroidManifest.xml", "resources.arsc") or (
                        info.filename.startswith("classes") and info.filename.endswith(".dex")
                        and info.filename != "classes.dex"):
                    continue
                candidate.writestr(info, baseline.read(info))
            for name, (info, data) in linked_entries.items():
                candidate.writestr(info, data)
            for i, path in enumerate(project_dex, 2):
                candidate.writestr(f"classes{i}.dex", path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
            candidate.writestr("lib/arm64-v8a/liblsx_device_info.so", args.probe.read_bytes(),
                              compress_type=zipfile.ZIP_STORED)
    java = args.java_home / "bin/java.exe"
    signer = args.build_tools / "lib/apksigner.jar"
    aligner = args.build_tools / "zipalign.exe"
    subprocess.run([str(aligner), "-P", "16", "4", str(unsigned), str(aligned)], check=True)
    subprocess.run([str(java), "-jar", str(signer), "sign", "--ks", str(args.keystore),
                    "--ks-key-alias", "androiddebugkey", "--ks-pass", "pass:android",
                    "--key-pass", "pass:android", "--out", str(signed), str(aligned)], check=True)
    subprocess.run([str(java), "-jar", str(signer), "verify", str(signed)], check=True)
    subprocess.run([str(aligner), "-c", "-P", "16", "4", str(signed)], check=True)
    unchanged = {}
    with zipfile.ZipFile(args.baseline) as baseline, zipfile.ZipFile(signed) as candidate:
        assert len(candidate.namelist()) == len(set(candidate.namelist())), "Duplicate entries"
        for name in baseline.namelist():
            if name.startswith(("lib/", "assets/")):
                assert baseline.read(name) == candidate.read(name), f"Baseline payload changed: {name}"
                unchanged[name] = digest(candidate.read(name))
        for name in candidate.namelist():
            if name not in baseline.namelist():
                assert name in linked_entries or name.startswith("classes") or name == (
                    "lib/arm64-v8a/liblsx_device_info.so") or signature(name), name
    record = {
        "scope": "menu-only; baseline runtimes and game assets preserved, not current-tree native build",
        "baseline": str(args.baseline), "baselineSha256": args.baseline_sha256.lower(),
        "apk": str(signed), "sha256": digest(signed.read_bytes()),
        "probeSha256": digest(args.probe.read_bytes()), "unchangedPayloadHashes": unchanged,
        "status": "built-not-device-verified"
    }
    with (args.out / "provenance.json").open("x", encoding="utf-8") as output:
        json.dump(record, output, indent=2)
    print(json.dumps({k: v for k, v in record.items() if k != "unchangedPayloadHashes"}, indent=2))


if __name__ == "__main__":
    main()
