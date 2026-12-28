"""Same-core bounded CPU/wall stages; no FPS or assumed GPU-time claim."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
import sons_primary_parity_control as p
import inspect_own_ps5_stages as inspect


def main(label):
    assert label.isalnum()
    owner, _ = p.owned()
    assert Path(owner['nativeUpdate']['source']).name in ('lsx4-sons-r99-20261028', 'lsx4-sons-r101-20261028')
    root = Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b')
    assert shutil.disk_usage(root).free > 40*1024*1024
    assert shutil.disk_usage(p.ROOT).free > 30*1024*1024
    out = root/('stage-cause-' + label)
    out.mkdir(exist_ok=False)
    receipt = dict(owner=owner, notFpsAcceptance=True, nativeChanges=False,
                   sourceSha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    guard = subprocess.Popen([*p.D.base, 'shell', 'input', 'swipe', '185', '205', '185', '205', '55000'],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        (out/'before.png').write_bytes(p.D.call('exec-out', 'screencap', '-p').stdout)
        p.begin_input_watch()
        time.sleep(3)
        p.begin_stage_accounting()
        time.sleep(12)
        inspect.main(label, out)
        (out/'native-logcat.txt').write_bytes(p.D.call('logcat', '-d', '--pid', str(owner['pid']), '-T', owner['logStart']).stdout)
        (out/'after.png').write_bytes(p.D.call('exec-out', 'screencap', '-p').stdout)
        receipt['completed'] = True
    except BaseException as error:
        receipt['error'] = repr(error)
        print('Stage capture failed: ' + repr(error), flush=True)
        raise
    finally:
        guard.wait(timeout=65)
        receipt['guardReleased'] = guard.returncode == 0
        with (out/'receipt.json').open('x') as stream:
            json.dump(receipt, stream, indent=2)
        p.close()
        p.restore()
    print(out, flush=True)


if __name__ == '__main__':
    main(sys.argv[1])
