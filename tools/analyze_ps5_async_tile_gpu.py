"""Post-retirement timestamp observations, never a complete GPU-busy/FPS claim."""
import collections
import hashlib
import json
from pathlib import Path
import re
import statistics
import sys


def infer_tick_period(rows):



    lower=max((r['span-ns']-.5)/(r['last']-r['first']) for r in rows)
    upper=min((r['span-ns']+.5)/(r['last']-r['first']) for r in rows)
    assert 0<lower<=upper, 'Timestamp observations disagree beyond original log rounding'
    period=(lower+upper)/2
    assert all(abs((r['last']-r['first'])*period-r['span-ns'])<=.500001 for r in rows)
    return period


def analyze(folder,source=None):
    recovered=source is not None
    source=Path(source) if recovered else folder/'native-logcat.txt'
    raw=source.read_bytes()
    rows=[]
    for line in raw.decode(errors='replace').splitlines():
        if 'async-tile-gpu ' not in line:
            continue
        assert 'real-retired=1 no-extra-wait=1 diagnostic-overlap=possible' in line
        rows.append({k:int(v) for k,v in re.findall(
            r'(slot|frame|width|height|draws|attachments|colors|span-ns|first|last)=([0-9.]+)',line)})
    assert rows and len({r['slot'] for r in rows})==len(rows)<=8192
    assert all(set(r)=={'slot','frame','width','height','draws','attachments','colors','span-ns','first','last'}
               and 0<r['draws']<=64 and 0<r['span-ns'] and r['first']<r['last'] for r in rows)


    period=infer_tick_period(rows)
    by_frame=collections.defaultdict(list)
    by_shape=collections.defaultdict(list)
    for r in rows:
        by_frame[r['frame']].append(r)
        by_shape[tuple(r[k] for k in ('width','height','draws','attachments','colors'))].append(r['span-ns'])
    frames=[]
    for frame,observations in sorted(by_frame.items())[1:-1]:
        intervals=sorted((r['first'],r['last']) for r in observations)
        begin,end=intervals[0]
        union=0
        for a,b in intervals[1:]:
            if a<=end:
                end=max(end,b)
            else:
                union+=end-begin
                begin,end=a,b
        union+=end-begin
        frames.append(dict(frame=frame,groups=len(observations),draws=sum(r['draws'] for r in observations),
            observedIntervalUnionMs=union*period/1e6,
            firstToLastSpanMs=(max(r['last'] for r in observations)-min(r['first'] for r in observations))*period/1e6))
    shapes=[dict(shape=list(shape),observations=len(v),medianUs=statistics.median(v)/1000,maxUs=max(v)/1000)
            for shape,v in sorted(by_shape.items(),key=lambda kv:sum(kv[1]),reverse=True)]
    result=dict(records=len(rows),frames=len(frames),periodNanosecondsInferredFromRoundedLog=period,
        nativeLogSha256=hashlib.sha256(raw).hexdigest(),nativeLogSource=str(source),
        separateRecoveredLog=recovered,
        owner=json.loads((folder/'receipt.json').read_text())['owner'],perFrame=frames,byShape=shapes,
        medianObservedIntervalUnionMs=statistics.median(r['observedIntervalUnionMs'] for r in frames),
        medianFirstToLastSpanMs=statistics.median(r['firstToLastSpanMs'] for r in frames),
        fpsClaim=False,totalGpuBusyClaim=False,
        limitations=['Only successfully retired, submitted tile-pass wrappers are observed.',
            'Copies, compute, standalone passes and other queue work are not fully covered.',
            'TOP/BOTTOM intervals can include overlapping earlier queue work.',
            'Union avoids double-counting observed overlap; it is NOT total GPU busy time.',
            'The instrumented window is separate from the original ordinary20s FPS window.',
            'First and last logical frames excluded; no fabricated capacity/full8s acceptance.'])
    destination=folder/('gpu-tile-observations-recovered.json' if recovered else 'gpu-tile-observations.json')
    with destination.open('x') as stream:
        json.dump(result,stream,indent=2)
    print(json.dumps(dict(path=str(destination),records=result['records'],frames=result['frames'],
        medianObservedIntervalUnionMs=result['medianObservedIntervalUnionMs'],
        medianFirstToLastSpanMs=result['medianFirstToLastSpanMs'],totalGpuBusyClaim=False)))


if __name__=='__main__':analyze(Path(sys.argv[1]))
