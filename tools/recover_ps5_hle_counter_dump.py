"""Retain the already-produced dump after a consumed-request host-side race."""
import hashlib
import json
from pathlib import Path
import re
import sons_primary_parity_control as p

p.idle()
assert p.state()['status'] == 'restored'
root = Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030/counters-R80CountersFullHeap')
receipt = json.loads((root/'receipt.json').read_text())
assert receipt['owner']['pid'] == 58236 and receipt['owner']['start'] == '24537717'
assert p.state()['primaryCore'] == receipt['owner']['primaryCore']
raw = p.D.app('cat', 'files/lsx4-home/claude-ps5-hle-dump.txt').stdout
text = raw.decode().replace('\r', '')
positions = list(re.finditer(r'(?m)^dump now_ms=(\d+)$', text))
assert positions
last_text = text[positions[-1].start():]
last = last_text.encode()


captured = (p.ROOT/'R80CounterBeforeProbe-logcat.txt').read_text()
owned_tids = set(re.findall(r'(?m)^\S+ \S+ +58236 +(\d+) ', captured))
dump_tids = set(re.findall(r'(?m)^tid=(\d+) ', last_text))
assert len(owned_tids & dump_tids) >= 3, 'Latest dump must contain the recorded owned native threads'
counts = [dict(nid=n, calls=int(c), delta=int(d), errors=int(e), errorDelta=int(ed))
    for n,c,d,e,ed in re.findall(r'hle symbol=(\S+) calls=(\d+) delta=(\d+) errors=(\d+) error_delta=(\d+)', last.decode())]
assert counts
counts.sort(key=lambda r:r['delta'], reverse=True)
with (root/'recovered-full-dump.txt').open('xb') as output: output.write(raw)
with (root/'recovered-last-dump.txt').open('xb') as output: output.write(last)
report = dict(pid=58236, start='24537717', dumpMs=int(positions[-1][1]),
    fullDumpSha256=hashlib.sha256(raw).hexdigest(), counts=counts,
    matchedOwnedThreadIds=sorted(owned_tids & dump_tids),
    note='Only baseline dump produced. Counts include startup and gameplay; NOT an eight-second delta/FPS proof.')
with (root/'recovered-counts.json').open('x') as output: json.dump(report, output, indent=2)
print(json.dumps(dict(note=report['note'], counts=counts[:30]), indent=2))
