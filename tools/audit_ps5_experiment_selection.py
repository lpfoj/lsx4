"""Read-only comparison of source selectors and active private-app markers."""
import json
from pathlib import Path
import re
import shlex
import sons_primary_parity_control as p

repo = Path(__file__).resolve().parents[1]
source_markers = set()
legacy_markers = set()
for path in (repo / 'src/executor/ps5_desktop').glob('*'):
    if path.suffix in ('.cpp', '.h', '.inl'):
        source_markers.update(re.findall(r'"(diag-ps5-[A-Za-z0-9-]+)"', path.read_text()))
        legacy_markers.update(re.findall(r'(claude-ps5-[A-Za-z0-9-]+)"', path.read_text()))
p.pins()
result = p.D.script(r'''
for m in files/lsx4-home/diag-ps5-*; do
  case "$m" in *.off*|*.before*) continue;; esac
  [ -f "$m" ] || continue
  printf '%s\t' "${m##*/}"
  toybox base64 -w 0 "$m"
  printf '\n'
done
''').stdout.decode()
import base64
active = {}
for line in result.splitlines():
    name, content = line.split('\t')
    active[name] = base64.b64decode(content).decode()
legacy = {}
script = 'for m in ' + ' '.join(shlex.quote('files/lsx4-home/'+n) for n in sorted(legacy_markers)) + r'''; do
  [ -f "$m" ] || continue
  printf '%s\t' "${m##*/}"
  head -c 256 "$m" | toybox base64 -w 0
  printf '\n'
done
'''
for line in p.D.script(script).stdout.decode().splitlines():
    name, content = line.split('\t')
    legacy[name] = base64.b64decode(content).decode(errors='replace')
print(json.dumps(dict(core=p.state()['primaryCore'], active=active, activeLegacyMarkerPrefixes=legacy,
    sourceSelectorCount=len(source_markers),
    notActive=sorted(source_markers-active.keys()),
    warning='Present marker is not proof that all resolver parents selected it; notActive includes diagnostics and incompatible experiments.'), indent=2))
