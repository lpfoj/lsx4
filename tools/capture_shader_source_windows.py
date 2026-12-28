"""Read-only bounded code-window observations, never a cache certificate."""
import hashlib
import json
from pathlib import Path
import time
import sons_primary_parity_control as p

owner, maps = p.owned()
target = Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030/shader-source-R78')
target.mkdir(exist_ok=False)
addresses = (0x6bceb5100, 0x6c0c75600, 0x6c0c34300)
rows = []
for address in addresses:
    assert any(int(row.split()[0].split('-')[0], 16) <= address and
               address + 16384 <= int(row.split()[0].split('-')[1], 16) and
               row.split()[1].startswith('r') for row in maps.splitlines())
for sample in range(2):
    for address in addresses:
        current, _ = p.owned()
        assert (current['pid'], current['start']) == (owner['pid'], owner['start'])
        result = p.D.call('exec-out', 'run-as', 'app.lsx4.android', 'dd',
            'if=/proc/' + str(owner['pid']) + '/mem', 'bs=1', 'skip=' + str(address),
            'count=16384', 'status=none', check=False)
        assert result.returncode == 0 and len(result.stdout) == 16384, 'Read denied; no security fallback'
        path = target / (format(address, 'x') + '-' + str(sample) + '.bin')
        with path.open('xb') as output:
            output.write(result.stdout)
        rows.append(dict(address=address, sample=sample, sha256=hashlib.sha256(result.stdout).hexdigest()))
    time.sleep(.3)
with (target / 'receipt.json').open('x', encoding='utf-8') as output:
    json.dump(dict(owner=owner, notCacheProof=True, method='same-uid-read-only-no-pause', windows=rows), output, indent=2)
print('Six exact source windows captured; differences require actual decoder validation')
