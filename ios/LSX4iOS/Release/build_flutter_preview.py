#!/usr/bin/env python3
"""Build an iOS preview with the shared Flutter launcher on top of a released app.

Takes a released candidate (its app bundle and recorded release link), recompiles only
the Swift overlay from this branch plus LSX4FlutterLauncher.swift against the Flutter
frameworks from `flutter build ios-framework`, relinks the host with Flutter, embeds the
frameworks and signs for recipient re-signing, like the release recipes. The native
runtime objects are the released ones; nothing else changes.

Example (Mac):
  python3 build_flutter_preview.py --app-sources ~/claude-lsx4-tools/unified/ios-app \\
      --frameworks ~/claude-lsx4-tools/unified/frameworks/Release \\
      --base ~/claude-lsx4-tools/bb/codex-release-128.9934/release-candidate \\
      --swift-command ~/claude-lsx4-tools/bb/ctl/swift-command.json \\
      --output ~/claude-lsx4-tools/unified/build-preview-1 --version 128.9934.1
"""
import argparse
import hashlib
import json
import plistlib
import shutil
import subprocess
from pathlib import Path

HOST = "LSX4RuntimeProbe"
EXTRA_SOURCES = ("GoldCinematicHome.swift", "LSX4FlutterLauncher.swift")
FLUTTER_FRAMEWORKS = ("Flutter", "App")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(out, name, args):
    args = [str(a) for a in args]
    (out / f"{name}-command.json").write_text(json.dumps(args, indent=1) + "\n")
    with (out / f"{name}.log").open("w") as log:
        result = subprocess.run(args, stdout=log, stderr=subprocess.STDOUT, timeout=900)
    if result.returncode:
        raise SystemExit(f"{name} failed:\n" + (out / f"{name}.log").read_text(errors="replace")[-4000:])
    print(name, "PASS", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--app-sources", type=Path, required=True, help="LSX4iOS/App of this branch")
    ap.add_argument("--frameworks", type=Path, required=True, help="flutter build ios-framework .../Release")
    ap.add_argument("--base", type=Path, required=True, help="released candidate with Payload/ and release-link-command.json")
    ap.add_argument("--swift-command", type=Path, required=True, help="recorded overlay swiftc command")
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--version", required=True)
    ap.add_argument("--input-map", type=Path, action="append", default=[],
                    help="recover_link_inputs.py output: {found: {missing: original}}; may repeat")
    ap.add_argument("--flutter-default", action="store_true", help="open the Flutter launcher unless the user turned it off")
    args = ap.parse_args()
    sources, frameworks, base, out = (p.resolve() for p in (args.app_sources, args.frameworks, args.base, args.output))
    assert not out.exists(), "choose a new output directory"
    out.mkdir(parents=True)
    slices = {name: frameworks / f"{name}.xcframework/ios-arm64/{name}.framework" for name in FLUTTER_FRAMEWORKS}
    for name, path in slices.items():
        assert (path / name).is_file(), path

    swift = json.loads(args.swift_command.read_text())
    swift = [str(sources / Path(a).name) if a.endswith(".swift") else a for a in swift]
    listed = {Path(a).name for a in swift if a.endswith(".swift")}
    swift += [str(sources / name) for name in EXTRA_SOURCES if name not in listed]
    for flag, name in (("-o", "overlay.a"), ("-emit-module-path", "overlay.swiftmodule"),
                       ("-emit-objc-header-path", "LSX4Overlay-Swift.h")):
        swift[swift.index(flag) + 1] = str(out / name)
    swift[1:1] = ["-F", str(slices["Flutter"].parent)]
    (out / "swift-sources.json").write_text(json.dumps(
        {Path(a).name: sha(a) for a in swift if a.endswith(".swift")}, indent=1) + "\n")
    run(out, "overlay-compile", swift)

    link = json.loads((base / "release-link-command.json").read_text())
    replaced = {}
    for path in args.input_map:
        replaced.update(json.loads(path.read_text())["found"])
    link = [replaced.get(a, a) for a in link]
    absent = [a for a in link if a.startswith("/") and a.endswith((".a", ".o")) and not Path(a).exists()]
    assert not absent, absent
    (out / "replaced-link-inputs.json").write_text(json.dumps(replaced, indent=1) + "\n")
    overlays = [a for a in link if a.endswith("overlay.a") or "liblsx4_console_overlay" in a]
    assert len(overlays) == 1, overlays
    link[link.index(overlays[0])] = str(out / "overlay.a")
    payload = out / "Payload"
    app = payload / f"{HOST}.app"
    payload.mkdir()
    subprocess.run(["cp", "-cR", base / "Payload" / f"{HOST}.app", app], check=True)
    link[link.index("-o") + 1] = str(app / HOST)
    for name, path in slices.items():
        link += ["-F", str(path.parent), "-framework", name]
    link.append("-Wl,-rpath,@executable_path/Frameworks")
    run(out, "link", link)

    for name, path in slices.items():
        target = app / "Frameworks" / path.name
        shutil.rmtree(target, ignore_errors=True)
        subprocess.run(["cp", "-cR", path, target], check=True)
        shutil.rmtree(target / "_CodeSignature", ignore_errors=True)
    info_path = app / "Info.plist"
    info = plistlib.loads(info_path.read_bytes())
    info["CFBundleShortVersionString"] = info["CFBundleVersion"] = args.version
    if args.flutter_default:
        info["LSX4FlutterLauncherDefault"] = True
    info_path.write_bytes(plistlib.dumps(info, fmt=plistlib.FMT_BINARY))

    host_entitlements = out / "host.plist"
    host_entitlements.write_bytes(plistlib.dumps({
        "com.apple.developer.kernel.extended-virtual-addressing": True,
        "com.apple.developer.kernel.increased-memory-limit": True,
        "get-task-allow": True,
    }))
    helper_entitlements = out / "helper.plist"
    helper_entitlements.write_bytes(plistlib.dumps({"get-task-allow": True}))
    for framework in sorted((app / "Frameworks").iterdir()):
        run(out, f"sign-{framework.stem}", ["codesign", "--force", "--sign", "-", framework])
    helper = app / "PlugIns/LSX4JITHelper.appex"
    if helper.is_dir():
        run(out, "sign-helper", ["codesign", "--force", "--sign", "-", "--entitlements", helper_entitlements, helper])
    run(out, "sign-host", ["codesign", "--force", "--sign", "-", "--entitlements", host_entitlements, app])
    run(out, "verify-signature", ["codesign", "--verify", "--deep", "--strict", app])
    ipa = out / f"LSX4-JIT-{args.version}-flutter-preview.ipa"
    run(out, "package", ["ditto", "-c", "-k", "--norsrc", "--keepParent", payload, ipa])
    (out / "candidate.json").write_text(json.dumps({
        "version": args.version, "base": str(base), "app": str(app), "ipa": str(ipa),
        "ipaSHA256": sha(ipa), "hostSHA256": sha(app / HOST), "flutterDefault": args.flutter_default,
        "frameworks": {name: sha(path / name) for name, path in slices.items()},
        "installed": False, "published": False,
    }, indent=1) + "\n")
    print(out / "candidate.json")


if __name__ == "__main__":
    main()
