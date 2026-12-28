"""Reversible, app-scoped Vulkan validation on the user's physical TECNO.

This is correctness evidence, never an FPS benchmark. It does not install an
APK, change game preferences, or clear logs. A temporary app-private PS4 core
can be staged explicitly, with previous cores preserved and a restoration lease.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import threading
import time

ADB = r"C:\Users\Litesav\AppData\Local\Android\Sdk\platform-tools\adb.exe"
SERIAL = "106272537B100263"
PACKAGE = "app.lsx4.android"
GLOBALS = {
    "enable_gpu_debug_layers": "1",
    "gpu_debug_app": PACKAGE,
    "gpu_debug_layers": "VK_LAYER_KHRONOS_validation",
    "gpu_debug_layer_app": PACKAGE,
}
SYNC_PROPERTY = "debug.vulkan.khronos_validation.validate_sync"
LAYER = "libVkLayer_khronos_validation.so"
SOURCE = "https://github.com/KhronosGroup/Vulkan-ValidationLayers/releases/download/vulkan-sdk-1.4.363.0/android-binaries-1.4.363.0.zip"
ARCHIVE_SHA = "9a3b8e32cb3330406dd4f3651594201635baee4528da8e2a5300e4f55e1a9cc7"


def adb(*args, check=True, timeout=30):
    result = subprocess.run([ADB, "-s", SERIAL, *args], capture_output=True,
                            timeout=timeout)
    if check and result.returncode:
        raise RuntimeError((args, result.stderr.decode(errors="replace")))
    return result


def text(*args):
    return adb(*args).stdout.decode(errors="replace").strip()


def app(*args, **kwargs):
    if args[0] == "cat":


        present = adb("shell", "run-as", PACKAGE, "test", "-f", args[1], check=False)
        if present.returncode:
            if kwargs.get("check", True):
                raise FileNotFoundError(args[1])
            return present
        return adb("exec-out", "run-as", PACKAGE, *args, **kwargs)
    return adb("shell", "-T", "run-as", PACKAGE, *args, **kwargs)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save(path, data):
    with path.open("xb") as output:
        output.write(data)


def no_game():
    rows = text("shell", "ps", "-A", "-o", "PID,NAME").splitlines()
    assert not any(row.split()[-1] == PACKAGE + ":game" for row in rows), rows


def pin():
    assert text("shell", "getprop", "ro.serialno") == SERIAL
    assert "DEBUGGABLE" in text("shell", "dumpsys", "package", PACKAGE)


def publish(root, state):
    temporary = root / "lease.next.json"
    temporary.write_text(json.dumps(state, indent=2), encoding="utf-8")
    temporary.replace(root / "lease.json")


def prepare(root, local_layer):
    pin()
    no_game()
    assert not (root / "lease.json").exists(), "Do not overwrite an earlier lease"
    root.mkdir(parents=True, exist_ok=True)
    layer = local_layer.read_bytes()
    import zipfile
    archive = local_layer.with_name("android-binaries.zip")
    assert digest(archive.read_bytes()) == ARCHIVE_SHA
    with zipfile.ZipFile(archive) as packed:
        members = [n for n in packed.namelist()
                   if n.endswith("arm64-v8a/" + LAYER)]
        assert len(members) == 1 and packed.read(members[0]) == layer
    assert layer[:4] == b"\x7fELF"
    before = {key: text("shell", "settings", "get", "global", key) for key in GLOBALS}
    assert before["gpu_debug_app"] in ("null", "", PACKAGE), before
    existing = app("cat", LAYER, check=False)
    assert existing.returncode or digest(existing.stdout) == digest(layer), \
        "Preserve another existing validator"
    apk = text("shell", "pm", "path", PACKAGE).removeprefix("package:")
    state = dict(status="preparing", serial=SERIAL, package=PACKAGE,
                 before=before, syncBefore=text("shell", "getprop", SYNC_PROPERTY),
                 source=SOURCE, archiveSha256=ARCHIVE_SHA, layerSha256=digest(layer),
                 existingIdenticalLayer=existing.returncode == 0,
                 apk=apk, apkSha256=text("shell", "sha256sum", apk).split()[0],
                 apkReinstalled=False, preferencesChanged=False,
                 performanceRun=False, backups={})
    for relative in ("shared_prefs/lsx4_settings.xml", "shared_prefs/lsx4_library_layout.xml",
                     "files/vulkan-driver-status.json", "files/guest-cpu-backend-status.json",
                     "files/executor-segv.log", "files/executor-runtime-death.log"):
        result = app("cat", relative, check=False)
        if result.returncode == 0:
            assert len(result.stdout) <= 8 * 1024 * 1024
            save(root / ("before-" + Path(relative).name), result.stdout)
            state["backups"][relative] = digest(result.stdout)
    publish(root, state)
    if existing.returncode:
        remote = "/data/local/tmp/lsx4-vvl-play-crash-20261031.so"
        present = adb("shell", "test", "-e", remote, check=False).returncode == 0
        if present:
            assert text("shell", "sha256sum", remote).split()[0] == digest(layer)
        else:
            adb("push", str(local_layer), remote, timeout=60)
        app("cp", "-n", remote, LAYER)
        app("chmod", "500", LAYER)
    assert digest(app("cat", LAYER).stdout) == digest(layer)
    enable(root)


def enable(root):
    pin()
    no_game()
    state = json.loads((root / "lease.json").read_text(encoding="utf-8"))
    assert state["status"] == "preparing"
    assert text("shell", "sha256sum", state["apk"]).split()[0] == state["apkSha256"]
    assert digest(app("cat", LAYER).stdout) == state["layerSha256"]
    try:
        for key, value in GLOBALS.items():
            assert text("shell", "settings", "get", "global", key) in (state["before"][key], value)
            adb("shell", "settings", "put", "global", key, value)
            assert text("shell", "settings", "get", "global", key) == value
        adb("shell", "setprop", SYNC_PROPERTY, "1")
        assert text("shell", "getprop", SYNC_PROPERTY) == "1"
        state["status"] = "active"
        publish(root, state)
    except BaseException:
        restore(root)
        raise
    print(json.dumps(dict(status="active", layerSha256=state["layerSha256"],
                          root=str(root), installedApkUnchanged=True)), flush=True)


def restore(root):
    pin()
    no_game()
    state = json.loads((root / "lease.json").read_text(encoding="utf-8"))
    for key, previous in state["before"].items():
        current = text("shell", "settings", "get", "global", key)
        assert current in (previous, GLOBALS[key]), (key, current)
        if previous == "null":
            adb("shell", "settings", "delete", "global", key)
        else:
            adb("shell", "settings", "put", "global", key, previous)
        assert text("shell", "settings", "get", "global", key) == previous
    current = text("shell", "getprop", SYNC_PROPERTY)
    assert current in (state["syncBefore"], "1"), current
    import shlex
    adb("shell", "setprop", SYNC_PROPERTY, shlex.quote(state["syncBefore"]))
    assert text("shell", "getprop", SYNC_PROPERTY) == state["syncBefore"]
    assert text("shell", "sha256sum", state["apk"]).split()[0] == state["apkSha256"]
    candidate = state.get("candidateCore")
    if candidate:
        assert text("shell", "run-as", PACKAGE, "sha256sum", candidate["path"]).split()[0] == candidate["sha256"]

        assert adb("shell", "run-as", PACKAGE, "test", "-e", candidate["parked"], check=False).returncode
        app("mv", candidate["path"], candidate["parked"])
        candidate["status"] = "parked"
    current_settings = app("cat", "shared_prefs/lsx4_settings.xml").stdout

    state["settingsByteIdentical"] = digest(current_settings) == state["backups"].get(
        "shared_prefs/lsx4_settings.xml")
    save(root / "after-lsx4_settings.xml", current_settings)
    import xml.etree.ElementTree as ET
    def preferences(data):
        return {node.attrib["name"]: (node.tag, node.attrib.get("value"),
                node.text if node.tag == "string" else None,
                tuple(sorted(child.text or "" for child in node)))
                for node in ET.fromstring(data)}
    before_settings = preferences((root / "before-lsx4_settings.xml").read_bytes())
    after_settings = preferences(current_settings)
    state["changedSettings"] = [name for name, value in before_settings.items()
                                if after_settings.get(name) != value]
    state["addedSettings"] = sorted(set(after_settings) - set(before_settings))
    state["originalSettingValuesPreserved"] = not state["changedSettings"]
    if not state["existingIdenticalLayer"]:
        assert digest(app("cat", LAYER).stdout) == state["layerSha256"]
        parked_layer = LAYER + ".off-play-crash-20261031"
        assert adb("shell", "run-as", PACKAGE, "test", "-e", parked_layer, check=False).returncode
        app("mv", LAYER, parked_layer)
        state["parkedLayer"] = parked_layer
    state["status"] = "restored"
    publish(root, state)
    print(json.dumps(dict(status="restored", settingsByteIdentical=state["settingsByteIdentical"],
                          originalSettingValuesPreserved=state["originalSettingValuesPreserved"],
                          changedSettings=state["changedSettings"], addedSettings=state["addedSettings"])), flush=True)


def stage(root, core):
    pin()
    no_game()
    assert PACKAGE not in text("shell", "ps", "-A", "-o", "NAME").splitlines()
    state = json.loads((root / "lease.json").read_text(encoding="utf-8"))
    assert state["status"] == "active" and "candidateCore" not in state
    expected = "eb0dcc888d626c33ec70201be66cedf0ae0e61e732b9a9dc7832cabc247b20c9"
    assert digest(core.read_bytes()) == expected
    destination = "files/runtime/liblsx4_executor_android.so"
    parked = destination + ".off-play-crash-20261031"
    assert adb("shell", "run-as", PACKAGE, "test", "-e", destination, check=False).returncode
    assert adb("shell", "run-as", PACKAGE, "test", "-e", parked, check=False).returncode
    remote = "/data/local/tmp/lsx4-play-crash-ps4-v4-20261031.so"
    if adb("shell", "test", "-e", remote, check=False).returncode:
        adb("push", str(core), remote, timeout=60)
    assert text("shell", "sha256sum", remote).split()[0] == expected
    state["candidateCore"] = dict(path=destination, parked=parked, sha256=expected,
                                  originalPresent=False, status="preparing")
    publish(root, state)
    app("cp", "-n", remote, destination + ".stage")
    assert text("shell", "run-as", PACKAGE, "sha256sum", destination + ".stage").split()[0] == expected
    app("mv", destination + ".stage", destination)
    state["candidateCore"]["status"] = "active"
    publish(root, state)
    print("New PS4 candidate staged; packaged library and APK untouched.", flush=True)


def advance(root, core):
    pin()
    no_game()
    assert PACKAGE not in text("shell", "ps", "-A", "-o", "NAME").splitlines()
    state = json.loads((root / "lease.json").read_text(encoding="utf-8"))
    candidate = state["candidateCore"]
    assert state["status"] == "active" and candidate["status"] == "active"
    proof = json.loads(core.with_name("android-arm64-release-verification.json").read_text())
    assert Path(proof["artifact"]).resolve() == core.resolve()
    assert proof["originalUnchanged"] and proof["sourceFreeze"]
    import build_android_crash_candidate
    assert json.loads(core.with_name("source-before.json").read_text()) == build_android_crash_candidate.inputs()
    expected = digest(core.read_bytes())
    assert proof["sha256"] == expected and expected != candidate["sha256"]
    assert text("shell", "run-as", PACKAGE, "sha256sum", candidate["path"]).split()[0] == candidate["sha256"]
    previous = candidate["path"] + ".previous-" + candidate["sha256"][:12]
    assert adb("shell", "run-as", PACKAGE, "test", "-e", previous, check=False).returncode
    remote = "/data/local/tmp/lsx4-play-crash-ps4-" + expected[:12] + ".so"
    if adb("shell", "test", "-e", remote, check=False).returncode:
        adb("push", str(core), remote, timeout=60)
    assert text("shell", "sha256sum", remote).split()[0] == expected
    stage_path = candidate["path"] + ".next"
    assert adb("shell", "run-as", PACKAGE, "test", "-e", stage_path, check=False).returncode
    app("cp", "-n", remote, stage_path)
    assert text("shell", "run-as", PACKAGE, "sha256sum", stage_path).split()[0] == expected
    state.setdefault("previousCores", []).append(dict(candidate, path=previous))
    app("mv", candidate["path"], previous)
    app("mv", stage_path, candidate["path"])
    candidate["sha256"] = expected
    publish(root, state)
    print("New frozen PS4 candidate active; preceding core preserved at " + previous, flush=True)


def capture(root, name, seconds, since=None):
    import re
    pin()
    assert re.fullmatch(r"[a-zA-Z0-9-]+", name) and 5 <= seconds <= 180
    assert since is None or re.fullmatch(r"[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}", since)
    out = root / name
    out.mkdir()
    uid = text("shell", "cmd", "package", "list", "packages", "-U", PACKAGE).split("uid:")[-1]
    process = subprocess.Popen([ADB, "-s", SERIAL, "logcat", "--uid=" + uid,
                                "-T", since or "1", "-v", "threadtime"], stdout=subprocess.PIPE)
    save(out / "capture-window.json", json.dumps(dict(
        serial=SERIAL, package=PACKAGE, uid=uid, since=since,
        liveDurationSeconds=seconds, maxLogBytes=24 * 1024 * 1024)).encode())
    count = [0]
    def consume():
        with (out / "app-logcat.txt").open("xb") as log:
            for line in iter(process.stdout.readline, b""):
                if count[0] + len(line) > 24 * 1024 * 1024:
                    break
                log.write(line)
                log.flush()
                count[0] += len(line)
    thread = threading.Thread(target=consume, daemon=True)
    thread.start()
    print(json.dumps(dict(capture=str(out), seconds=seconds)), flush=True)
    try:
        time.sleep(seconds)
    finally:
        process.terminate()
        try:
            process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            process.kill()
        thread.join(timeout=4)
        for relative in ("files/vulkan-driver-status.json", "files/guest-cpu-backend-status.json",
                         "files/executor-segv.log", "files/executor-runtime-death.log"):
            result = app("cat", relative, check=False)
            if result.returncode == 0 and len(result.stdout) <= 8 * 1024 * 1024:
                save(out / Path(relative).name, result.stdout)
        save(out / "exit-info.txt", adb("shell", "dumpsys", "activity", "exit-info", PACKAGE).stdout)
        save(out / "crash-buffer.txt", adb("logcat", "-b", "crash", "-d", "-t", "300").stdout)
        save(out / "screen.png", adb("exec-out", "screencap", "-p").stdout)
    print(json.dumps(dict(completed=str(out), logBytes=count[0])), flush=True)


def shaders(root, capture_name, title_id):
    pin()
    import re
    assert re.fullmatch(r"[a-zA-Z0-9-]+", capture_name)
    assert re.fullmatch(r"CUSA[0-9]{5}", title_id)
    log = (root / capture_name / "app-logcat.txt").read_text(encoding="utf-8", errors="replace")
    namespaces = set(re.findall(r'shaderNamespace=(vk-shader-v1-[0-9a-f]{16})\b', log))
    assert len(namespaces) == 1, namespaces
    namespace = namespaces.pop()
    out = root / (capture_name + "-shaders")
    out.mkdir()
    relative = "files/lsx4-home/native/cache/" + title_id + "/" + namespace
    names = text("shell", "run-as", PACKAGE, "find", relative, "-maxdepth", "1", "-name", "*.spv").splitlines()
    assert 0 < len(names) <= 1024
    tools = Path('C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/29.0.14206865/shader-tools/windows-x86_64')
    records = []
    for name in names:
        assert name.startswith(relative + "/") and name.endswith(".spv") and ".." not in name
        data = app("cat", name).stdout
        assert 20 <= len(data) <= 2 * 1024 * 1024
        assert data[:4] == b"\x03\x02\x23\x07"
        assert digest(data) == text("shell", "run-as", PACKAGE, "sha256sum", name).split()[0]
        target = out / Path(name).name
        save(target, data)
        command = [str(tools / "spirv-val.exe"), str(target), "--target-env", "vulkan1.1",
                   "--relax-block-layout", "--uniform-buffer-standard-layout", "--scalar-block-layout"]
        result = subprocess.run(command, capture_output=True, timeout=30)
        save(target.with_suffix(".validation.txt"), result.stdout + result.stderr)
        dis = subprocess.run([str(tools / "spirv-dis.exe"), str(target)], capture_output=True, timeout=30)
        assert dis.returncode == 0
        save(target.with_suffix(".spvasm"), dis.stdout)
        records.append(dict(file=target.name, sha256=digest(data), valid=result.returncode == 0,
                            validation=(result.stdout + result.stderr).decode(errors="replace")))
    save(out / "verification.json", json.dumps(records, indent=2).encode())
    print(json.dumps(dict(shaders=len(records), invalid=[r for r in records if not r["valid"]])), flush=True)


def identity(root, name):
    pin()
    import re
    assert re.fullmatch(r"[a-zA-Z0-9-]+", name)
    out = root / name
    assert out.is_dir()
    state = json.loads((root / 'lease.json').read_text())
    assert state['status'] == 'active'
    pid = text('shell', 'pidof', PACKAGE + ':game')
    assert pid.isdigit()
    maps = app('cat', '/proc/' + pid + '/maps').stdout
    candidate = state['candidateCore']
    assert text('shell', 'run-as', PACKAGE, 'sha256sum', candidate['path']).split()[0] == candidate['sha256']
    inode = text('shell', 'run-as', PACKAGE, 'stat', '-c', '%i', candidate['path'])
    rows = [row.split(maxsplit=5) for row in maps.decode().splitlines()]
    assert any(len(row) == 6 and row[1] == 'r-xp' and row[4] == inode and
               row[5].endswith('/' + candidate['path']) for row in rows)
    assert any(len(row) == 6 and row[1] == 'r-xp' and row[5].endswith('/' + LAYER) for row in rows)
    assert text('shell', 'sha256sum', state['apk']).split()[0] == state['apkSha256']
    save(out / 'live-core-maps.txt', maps)
    save(out / 'live-core-identity.json', json.dumps(dict(
        serial=SERIAL, package=PACKAGE, pid=int(pid), coreSha256=candidate['sha256'],
        executableMappingInode=inode, validatorMapped=True, installedApkUnchanged=True,
        apkSha256=state['apkSha256'])).encode())
    print('Live executable inode, frozen core hash, validator and unchanged APK verified.')


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "enable", "stage", "advance", "restore", "capture", "screen", "shaders", "identity"))
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--layer", type=Path)
    parser.add_argument("--core", type=Path)
    parser.add_argument("--name", default="capture")
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--title-id", default="CUSA09747")
    parser.add_argument("--since")
    args = parser.parse_args()
    if args.action == "prepare":
        assert args.layer
        prepare(args.output, args.layer)
    elif args.action == "restore":
        restore(args.output)
    elif args.action == "enable":
        enable(args.output)
    elif args.action == "stage":
        assert args.core
        stage(args.output, args.core)
    elif args.action == "advance":
        assert args.core
        advance(args.output, args.core)
    elif args.action == "capture":
        capture(args.output, args.name, args.seconds, args.since)
    elif args.action == "shaders":
        shaders(args.output, args.name, args.title_id)
    elif args.action == "identity":
        identity(args.output, args.name)
    else:
        pin()
        save(args.output / (args.name + ".png"), adb("exec-out", "screencap", "-p").stdout)
