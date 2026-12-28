"""Shared data catalog for both platforms: shared/catalog/ -> Android and iOS files.

  python tools/unified/catalog.py generate   # write the platform files from shared/catalog
  python tools/unified/catalog.py check      # fail if a platform file drifted from shared/catalog
  python tools/unified/catalog.py bootstrap  # one-time import of the current platform files

Contents of shared/catalog/:
  compatibility/catalog.json, compatibility/performance.json, compatibility/ios-observations.json
      copied byte-for-byte to Android res/raw and iOS Resources.
  patches/catalog.json
      one record per game patch: the common fields (iOS schema), "platforms", and an
      "android" block holding only what the Android record needs on top (string key
      "title", "native", fields Android omits or sets differently).
  patches/<Game>.xml
      every patch body as a <Metadata LSX4Id="..."> block. Android gets the file with its
      platform's blocks (LSX4Id stripped); iOS gets each block inline in IOSGamePatches.json.

  optimizations/managed.json
      managed optimizations: one record per option with "platforms" (where the runtime
      honours it) and optional "listedOn" (where the settings page lists it, default both),
      "requires" (an option that must be on with it) and "choices" (non-boolean options).
      iOS gets IOSManagedOptimizations.json ("available" = runs on iOS).

  presets/cpu-base.xml
      CPU preferences the iOS profiles are resolved with (an all-games profile plus two
      per-game choices, reconstructed 2026-11-16 from the shipped profiles). The Android
      resolver (CpuTuningSettings + GameDB) turns it into ios/.../CpuProfiles/<TITLE>.ini
      through RuntimeCore/export_android_cpu_profiles.py, so a GameDB change reaches iOS
      with `generate`. Needs a JDK (LSX4_JDK or JAVA_HOME); without one CPU profiles are
      skipped and reported.
  presets/cpu-extra/<TITLE>.ini
      hand-made profiles the resolver does not produce, copied as is (iOS only for now).
  presets/titles.json
      per-title setting defaults that sit between a game's own choice and the global
      value, per platform. `check` verifies them against Android
      GameProfileSettings.titleDefaults() and the iOS LocalLaunch
      LSX4_APPLE_MANAGED_DISABLE_MASK; the shared UI reads them from ui/assets/catalog.

The shared Flutter UI reads ui/assets/catalog/ (generated here too): the managed
catalogue as is and patches.json, the patch records without their XML bodies.

Adding a patch: add its record (platforms ["android", "ios"]) and its <Metadata> block,
run `generate`, and both apps carry it.
"""
import copy
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
SHARED = ROOT / "shared" / "catalog"
ANDROID_MAIN = ROOT / "android-app" / "app" / "src" / "main"
IOS_RESOURCES = ROOT / "ios" / "LSX4iOS" / "Resources"

UI_CATALOG = ROOT / "ui" / "assets" / "catalog"


COMPATIBILITY = {
    "catalog.json": [ANDROID_MAIN / "res/raw/compatibility_catalog.json", IOS_RESOURCES / "compatibility_catalog.json",
                     UI_CATALOG / "compatibility_catalog.json"],
    "performance.json": [ANDROID_MAIN / "res/raw/compatibility_performance.json",
                         IOS_RESOURCES / "compatibility_performance.json", UI_CATALOG / "compatibility_performance.json"],
    "ios-observations.json": [IOS_RESOURCES / "ios-gameplay-observations.json", UI_CATALOG / "ios_observations.json"],
}
ANDROID_PATCHES = ANDROID_MAIN / "assets/game_patches.json"
ANDROID_PATCH_XML = ANDROID_MAIN / "assets/patches/lsx4-bundled"
IOS_PATCHES = IOS_RESOURCES / "IOSGamePatches.json"
IOS_MANAGED = IOS_RESOURCES / "IOSManagedOptimizations.json"
IOS_MANAGED_FIELDS = ("key", "labelKey", "label", "defaultEnabled", "hintKey", "nativeOption")
IOS_CPU = IOS_RESOURCES / "CpuProfiles"
CPU_EXPORTER = ROOT / "ios" / "LSX4iOS" / "RuntimeCore" / "export_android_cpu_profiles.py"
CPU_RESOLVER = ANDROID_MAIN / "java" / "app" / "lsx4" / "android" / "CpuTuningSettings.java"
COMMON_FIELDS = ("id", "preferenceKey", "label", "marker", "activeWhenChecked", "defaultEnabled",
                 "group", "conflicts", "note", "author", "version", "category")
BLOCK = re.compile(r'<Metadata\b[^>]*\bLSX4Id="([^"]+)"[^>]*>.*?</Metadata>', re.S)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, data, indent):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=indent) + "\n", encoding="utf-8", newline="\n")




def android_default(common):
    """Android record derived from the common fields alone."""
    record = {"id": common["id"]}
    if common.get("label"):
        record["label"] = common["label"]
    record["preferenceKey"] = common["preferenceKey"]
    if common.get("marker"):
        record["marker"] = common["marker"]
    if common.get("group"):
        record["group"] = common["group"]
    record["inverted"] = not common["activeWhenChecked"]
    if common.get("defaultEnabled"):
        record["defaultEnabled"] = True
    if common.get("conflicts"):
        record["conflicts"] = common["conflicts"]
    return record


def android_record(patch):
    record = android_default(patch)
    extra = patch.get("android", {})
    for key in extra.get("omit", []):
        record.pop(key, None)
    record.update(extra.get("set", {}))
    return record


def android_override(common, actual):
    """Smallest android block that turns android_default(common) into `actual`."""
    derived = android_default(common)
    block = {}
    omit = sorted(k for k in derived if k not in actual)
    changed = {k: v for k, v in actual.items() if derived.get(k, object()) != v}
    if omit:
        block["omit"] = omit
    if changed:
        block["set"] = changed
    return block


def blocks(xml_text):
    return {m.group(1): re.sub(r'\s+LSX4Id="[^"]+"', "", m.group(0), count=1) for m in BLOCK.finditer(xml_text)}


def android_xml(game_xml, keep_ids):
    """The Android bundled file: header, <Patch>, TitleID, then the kept blocks only."""
    def keep(match):
        return re.sub(r'\s+LSX4Id="[^"]+"', "", match.group(0), count=1) if match.group(1) in keep_ids else ""
    text = BLOCK.sub(keep, game_xml)
    return re.sub(r"\n\s*\n(\s*)(?=<Metadata|</Patch>)", r"\n\1", text)




def build_outputs():
    """Platform file path -> expected content (bytes for copies, parsed data otherwise)."""
    outputs = {}
    for name, targets in COMPATIBILITY.items():
        data = (SHARED / "compatibility" / name).read_bytes()
        for target in targets:
            outputs[target] = ("bytes", data)

    catalog = read_json(SHARED / "patches" / "catalog.json")
    android_games, ios_games, files_json = [], [], {}
    for game in catalog["games"]:
        game_xml = (SHARED / "patches" / game["xml"]).read_text(encoding="utf-8")
        bodies = blocks(game_xml)
        android_ids = [p["id"] for p in game["patches"] if "android" in p["platforms"]]
        android_games.append(dict({"name": game["name"], "titleIds": game["titleIds"]}, **game.get("android", {}),
                                  patches=[android_record(p) for p in game["patches"] if "android" in p["platforms"]]))
        outputs[ANDROID_PATCH_XML / game["xml"]] = ("xml", android_xml(game_xml, set(android_ids)))
        files_json[game["xml"]] = game["titleIds"]

        def ios_entry(patch):
            entry = {k: copy.deepcopy(patch[k]) for k in COMMON_FIELDS if k in patch}
            entry["xml"] = bodies.get(patch["id"], "") + patch.get("xmlTail", "")
            return entry
        ios_games.append({"id": game["id"], "name": game["name"], "titleIds": game["titleIds"],
                          "android": [ios_entry(p) for p in game["patches"] if "ios" in p["platforms"]],
                          "community": [ios_entry(p) for p in game.get("community", [])]})
    outputs[ANDROID_PATCHES] = ("json2", {"schemaVersion": catalog["androidSchemaVersion"], "games": android_games})
    outputs[ANDROID_PATCH_XML / "files.json"] = ("json2", files_json)
    outputs[IOS_PATCHES] = ("json1", {"games": ios_games})

    def ui_patch(patch):
        entry = {k: patch[k] for k in COMMON_FIELDS if k in patch}
        entry["platforms"] = patch.get("platforms", ["ios"])
        if "title" in patch.get("android", {}).get("set", {}):
            entry["titleKey"] = patch["android"]["set"]["title"]
        return entry
    outputs[UI_CATALOG / "patches.json"] = ("json1", {"games": [
        {"id": g["id"], "name": g["name"], "titleIds": g["titleIds"],
         "patches": [ui_patch(p) for p in g["patches"]],
         "community": [dict(ui_patch(p), platforms=["ios"]) for p in g.get("community", [])]}
        for g in catalog["games"]]})

    outputs[UI_CATALOG / "title_presets.json"] = ("bytes", (SHARED / "presets" / "titles.json").read_bytes())

    managed_bytes = (SHARED / "optimizations" / "managed.json").read_bytes()
    managed = json.loads(managed_bytes)
    outputs[UI_CATALOG / "managed_optimizations.json"] = ("bytes", managed_bytes)
    outputs[IOS_MANAGED] = ("json2", dict(
        {"options": [dict({k: o.get(k) for k in IOS_MANAGED_FIELDS}, available="ios" in o["platforms"],
                          category=o["category"]) for o in managed["options"] if "ios" in o.get("listedOn", ["android", "ios"])]},
        androidCommit=managed["androidCommit"]))
    return outputs


def java_strings(*paths):
    """`static final String NAME = "value";` constants (also split over two lines), by Class.NAME and NAME."""
    constants = {}
    for path in paths:
        text = path.read_text(encoding="utf-8")
        for name, value in re.findall(r'static final String (\w+)\s*=\s*"([^"]*)";', text):
            constants[f"{path.stem}.{name}"] = constants.setdefault(name, value)
        for name, ref in re.findall(r'static final String (\w+)\s*=\s*(\w+\.\w+);', text):
            constants[f"{path.stem}.{name}"] = constants[name] = ref
    return {name: constants.get(value, value) for name, value in constants.items()}


def android_title_defaults():
    java = ANDROID_MAIN / "java" / "app" / "lsx4" / "android"
    constants = java_strings(java / "VulkanDriverManager.java", java / "SettingsActivity.java")
    text = (java / "GameProfileSettings.java").read_text(encoding="utf-8")
    body = text[text.index("titleDefaults() {"):text.index("return Collections.unmodifiableMap(defaults);")]
    values = {}
    for variable, key, raw in re.findall(r'(\w+)\.put\((\w+\.\w+),\s*([^;]+)\);', body):
        raw = raw.strip()
        value = {"Boolean.TRUE": True, "Boolean.FALSE": False}.get(raw)
        if value is None:
            value = int(raw) if raw.isdigit() else constants[raw]
        values.setdefault(variable, {})[constants[key]] = value
    return {title: values[variable] for title, variable in
            re.findall(r'defaults\.put\("(\w+)",\s*Collections\.unmodifiableMap\((\w+)\)\)', body)}


def ios_disable_masks():
    masks = {}
    for path in sorted((IOS_CPU / "LocalLaunch").glob("*.json")):
        mask = read_json(path).get("environment", {}).get("LSX4_APPLE_MANAGED_DISABLE_MASK")
        if mask is not None:
            masks[path.stem] = int(mask)
    return masks


def title_preset_problems():
    titles = read_json(SHARED / "presets" / "titles.json")["titles"]
    options = {o["key"]: o for o in read_json(SHARED / "optimizations" / "managed.json")["options"]}
    problems = []
    android = {t["id"]: t["settings"]["android"] for t in titles if "android" in t["settings"]}
    if android != android_title_defaults():
        problems.append("presets/titles.json android settings differ from GameProfileSettings.titleDefaults()")
    expected = {}
    for title in titles:
        bits = [options[key]["nativeOption"] for key, value in title["settings"].get("ios", {}).items()
                if value is False and options.get(key, {}).get("nativeOption")]
        if bits:
            expected[title["id"]] = sum(1 << bit for bit in bits)
    if expected != ios_disable_masks():
        problems.append(f"presets/titles.json ios settings {expected} differ from LocalLaunch masks {ios_disable_masks()}")
    return problems


def lf(data):
    return data.replace(b"\r\n", b"\n")


def lf_sha(path):
    """Checksum that is the same on a Windows (CRLF) and a Mac (LF) checkout."""
    return hashlib.sha256(lf(Path(path).read_bytes())).hexdigest()


def find_jdk():
    for candidate in (os.environ.get("LSX4_JDK"), os.environ.get("JAVA_HOME")):
        if candidate and any((Path(candidate) / "bin" / name).exists() for name in ("javac", "javac.exe")):
            return Path(candidate)
    return None


def cpu_outputs(jdk):
    """iOS CPU profiles: PS4 titles of the iOS game catalogue from the Android resolver, plus cpu-extra."""
    outputs = {}
    with tempfile.TemporaryDirectory(prefix="lsx4-cpu-") as temp:
        subprocess.run([sys.executable, str(CPU_EXPORTER), "--jdk", str(jdk),
                        "--preferences", str(SHARED / "presets" / "cpu-base.xml"),
                        "--catalog", str(IOS_RESOURCES / "GameCatalog" / "catalog.json"),
                        "--output", temp], check=True, stdout=subprocess.DEVNULL)
        for profile in sorted(Path(temp).glob("CUSA*.ini")):
            outputs[IOS_CPU / profile.name] = ("text", lf(profile.read_bytes()))
    for profile in sorted((SHARED / "presets" / "cpu-extra").glob("*.ini")):
        outputs[IOS_CPU / profile.name] = ("text", lf(profile.read_bytes()))
    manifest = {"version": 1, "resolverSource": "android-app/app/src/main/java/app/lsx4/android/CpuTuningSettings.java",
                "resolverSha256": lf_sha(CPU_RESOLVER), "preferencesSha256": lf_sha(SHARED / "presets" / "cpu-base.xml"),
                "automaticPolicy": "resolved by shared native code on destination hardware",
                "checksums": "sha256 of the LF form",
                "profiles": {path.stem: hashlib.sha256(data).hexdigest() for path, (_, data) in outputs.items()}}
    outputs[IOS_CPU / "manifest.json"] = ("json2", manifest)
    return outputs


def xml_signature(text):
    """Order-preserving element/attribute structure, ignoring whitespace and comments."""
    root = ElementTree.fromstring(text.encode("utf-8"))
    return [(e.tag, sorted(e.attrib.items()), (e.text or "").strip()) for e in root.iter()]


def same(kind, path, expected):
    if not path.exists():
        return False
    if kind == "bytes":
        return path.read_bytes() == expected
    if kind == "text":
        return lf(path.read_bytes()) == expected
    if kind == "xml":
        return xml_signature(path.read_text(encoding="utf-8")) == xml_signature(expected)
    return read_json(path) == expected


def all_outputs():
    outputs = build_outputs()
    jdk = find_jdk()
    if jdk is None:
        print("cpu profiles: skipped (set LSX4_JDK or JAVA_HOME to a JDK)")
    else:
        outputs.update(cpu_outputs(jdk))
    return outputs


def generate():
    for path, (kind, expected) in all_outputs().items():
        if same(kind, path, expected):
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        if kind in ("bytes", "text"):
            path.write_bytes(expected)
        elif kind == "xml":
            path.write_text(expected, encoding="utf-8", newline="\n")
        else:
            write_json(path, expected, 2 if kind == "json2" else 1)
        print("wrote", path.relative_to(ROOT))


def check():
    drifted = [path for path, (kind, expected) in all_outputs().items() if not same(kind, path, expected)]
    for path in drifted:
        print("DRIFT", path.relative_to(ROOT))
    problems = title_preset_problems()
    for problem in problems:
        print("DRIFT", problem)
    print("catalog check:", "FAIL" if drifted or problems else "ok")
    return 1 if drifted or problems else 0




def keep_body(entry, record, bodies):
    xml = entry.get("xml", "")
    if not xml:
        return
    end = xml.rindex("</Metadata>") + len("</Metadata>")
    bodies.append((entry["id"], xml[:end]))
    if xml[end:]:
        record["xmlTail"] = xml[end:]


def bootstrap():
    for name, targets in COMPATIBILITY.items():
        contents = {t.read_bytes() for t in targets}
        assert len(contents) == 1, f"{name}: platform copies differ"
        (SHARED / "compatibility").mkdir(parents=True, exist_ok=True)
        (SHARED / "compatibility" / name).write_bytes(contents.pop())

    android = read_json(ANDROID_PATCHES)
    ios = read_json(IOS_PATCHES)
    files_json = read_json(ANDROID_PATCH_XML / "files.json")
    xml_by_titles = {tuple(ids): name for name, ids in files_json.items()}
    games = []
    for game_android, game_ios in zip(android["games"], ios["games"]):
        assert game_android["titleIds"] == game_ios["titleIds"]
        on_android = {p["id"]: p for p in game_android["patches"]}
        patches, bodies = [], []
        for entry in game_ios["android"]:
            common = {k: entry[k] for k in COMMON_FIELDS if k in entry}
            record = dict(common, platforms=["android", "ios"] if entry["id"] in on_android else ["ios"])
            if entry["id"] in on_android:
                block = android_override(common, on_android[entry["id"]])
                if block:
                    record["android"] = block
            patches.append(record)
            keep_body(entry, record, bodies)
        community = []
        for entry in game_ios.get("community", []):
            record = {k: entry[k] for k in COMMON_FIELDS if k in entry}
            community.append(record)
            keep_body(entry, record, bodies)
        xml_name = xml_by_titles[tuple(game_android["titleIds"])]
        original = (ANDROID_PATCH_XML / xml_name).read_text(encoding="utf-8")
        head = original[:original.index("<Metadata")]
        tail = original[original.rindex("</Metadata>") + len("</Metadata>"):]
        body = "".join("  " + re.sub(r"^<Metadata", f'<Metadata LSX4Id="{pid}"', xml, count=1) + "\n"
                       for pid, xml in bodies)
        (SHARED / "patches").mkdir(parents=True, exist_ok=True)
        (SHARED / "patches" / xml_name).write_text(head.rstrip(" ") + body + tail.lstrip("\n"),
                                                  encoding="utf-8", newline="\n")
        record = {"id": game_ios["id"], "name": game_ios["name"], "titleIds": game_ios["titleIds"], "xml": xml_name}
        android_extra = {k: v for k, v in game_android.items() if k not in ("name", "titleIds", "patches")}
        if android_extra:
            record["android"] = android_extra
        games.append(dict(record, patches=patches, community=community))
    write_json(SHARED / "patches" / "catalog.json",
               {"androidSchemaVersion": android["schemaVersion"], "games": games}, 2)
    print("bootstrapped", SHARED.relative_to(ROOT))


def bootstrap_managed():
    """One-time import of IOSManagedOptimizations.json (the Android page lists the same options)."""
    ios = read_json(IOS_MANAGED)
    options = []
    for o in ios["options"]:
        record = {k: o[k] for k in IOS_MANAGED_FIELDS}
        record["category"] = o["category"]
        record["platforms"] = ["android", "ios"] if o["available"] else ["android"]
        if o["key"] in ("managed_fsr", "managed_rcas"):

            record["platforms"], record["listedOn"] = ["ios"], ["ios"]
        if o["key"] == "managed_jit_trace_compilation":
            record["requires"] = "managed_tiered_jit"
        options.append(record)
    data = {"androidCommit": ios["androidCommit"], "options": options, "choices": [{
        "key": "managed_anisotropy_mode", "labelKey": "optimization_anisotropy_mode", "label": "Texture filtering",
        "hintKey": "optimization_limit_anisotropy_2x_hint", "category": "graphics", "default": 0,
        "legacy": {"key": "managed_limit_anisotropy_2x", "whenTrue": 2},
        "values": [{"value": 0, "labelKey": "optimization_anisotropy_guest", "label": "Game default"},
                   {"value": 1, "label": "1×"}, {"value": 2, "label": "2×"}],
        "platforms": ["android", "ios"]}]}
    write_json(SHARED / "optimizations" / "managed.json", data, 2)
    print("bootstrapped", (SHARED / "optimizations" / "managed.json").relative_to(ROOT))


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "check"
    sys.exit({"generate": generate, "check": check, "bootstrap": bootstrap, "bootstrap-managed": bootstrap_managed}[command]() or 0)
