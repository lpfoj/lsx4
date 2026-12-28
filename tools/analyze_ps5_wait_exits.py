"""Summarize bounded original wait outcomes, never extrapolate censored counts."""
import collections
import hashlib
import json
from pathlib import Path
import re
import statistics
import sys


def main(folder):
    receipt = json.loads((folder/'receipt.json').read_text())
    data = (folder/'wait-observations.txt').read_bytes()
    assert hashlib.sha256(data).hexdigest() == receipt['privateWaitReport']['sha256']
    names = dict(re.findall(r'^\d+\s+(\d+)\s+\[?([^\]\r\n]+)\]?\s*$',
                           (folder/'threads.txt').read_text(), re.M))
    records = []
    for line in data.decode().splitlines():
        kind = line.split()[0]
        assert kind in ('wait', 'wake') and line.endswith('observer-only=1')
        values = dict(re.findall(r'([\w-]+)=([^\s]+)', line))
        record = {key: int(value, 0) for key, value in values.items()}
        record.update(kind=kind, name=names.get(str(record['tid']), 'unknown'))
        records.append(record)
    for kind in ('wait', 'wake'):
        numbers = sorted(r['n'] for r in records if r['kind'] == kind)
        assert numbers and numbers == list(range(len(numbers))) and len(numbers) <= 1024
    groups = collections.defaultdict(list)
    for record in records:
        if record['kind'] == 'wait':
            groups[record['tid']].append(record)
    summaries = []
    for tid, waits in groups.items():
        assert len(waits) <= 8
        addresses = set(w['address'] for w in waits)
        wakes = [w for w in records if w['kind'] == 'wake' and w['address'] in addresses]
        durations = [w['elapsed-ns']/1e6 for w in waits]
        summaries.append(dict(tid=tid, name=waits[0]['name'], guestThread=waits[0]['guest-thread'],
            capturedLongWaits=len(waits), addresses=[hex(a) for a in addresses],
            deadlinesNanoseconds=sorted({w['deadline-ns'] for w in waits}),
            exits=dict(collections.Counter(str(w['exit']) for w in waits)),
            notified=sum(w['notified'] for w in waits),
            minMs=min(durations), medianMs=statistics.median(durations), maxMs=max(durations),
            observedMatchingWakes=wakes, waits=waits))
    summaries.sort(key=lambda x: (x['guestThread'], x['tid']))
    result = dict(owner=receipt['owner'], waitThreads=summaries,
        records=len(records), capturedCountsAreCensored=True,
        limits='At most8longwaits and16wakes perthread,1024perkind,totalone8sdiagnosticwindow',
        exitLegend={'1':'initial compare mismatch','2':'guest deadline','3':'interrupted',
                    '4':'original20ms slice','5':'notified','6':'value changed'},
        note='last-original-load precedes the final park on a slice exit; not an extra post-wait load. No FPS or all-call-count claim.')
    with (folder/'wait-exit-analysis.json').open('x') as stream:
        json.dump(result, stream, indent=2)
    print(json.dumps([{k: v for k,v in s.items() if k not in ('waits','observedMatchingWakes')}
                      for s in summaries[:8]], indent=1), flush=True)


if __name__ == '__main__':
    main(Path(sys.argv[1]))
