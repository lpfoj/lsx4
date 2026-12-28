"""Eight-second own-process CPU sample, always separate from the FPS window."""
import json
from pathlib import Path
import runpy
import sys
import types
import sons_primary_parity_control as p

label = sys.argv[1]
assert label.isalnum()
owner, _ = p.owned()
output_root=Path(r'D:/LProj/PetProj/artifacts/ps5-live-profiles-20261031')
output_root.mkdir(parents=True,exist_ok=True)
snapshot = dict(owner, ps5=owner['primaryCore'], endpoint='10AG263F1B001HM')
authority = output_root / ('cpu-owner-' + str(owner['pid']) + '-' + label + '.json')
assert not authority.exists()
authority.write_text(json.dumps(snapshot, indent=2), encoding='utf-8')
sys.modules['run_candidate'] = types.SimpleNamespace(run=types.SimpleNamespace(
    ROOT=output_root, STATE=authority, REMOTE=p.RUNTIME))
symbols = Path(owner['nativeUpdate']['source']) / 'liblsx4_executor_ps5_android.so.linked'
sys.argv = ['capture_profile.py', '--run', str(output_root), '--out',
            str(output_root / ('cpu-' + str(owner['pid']) + '-' + label)), '--symbols', str(symbols)]
runpy.run_path(r'D:\LProj\PetProj\artifacts\sons-clock-dispatch-r32-20261026\capture_profile.py', run_name='__main__')
p.owned()
