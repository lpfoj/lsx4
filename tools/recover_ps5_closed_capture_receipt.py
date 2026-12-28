"""Recover missing outer bookkeeping after ENOSPC, without a new game run.

Never overwrite an existing receipt or infer a successful native wait. The
underlying deep recorder, exact closed/restored owner and original streams must
all already exist. Recovery provenance remains explicit in the new receipt.
"""
import hashlib
import json
from pathlib import Path
import re
import sys
import time
import sons_primary_parity_control as p

ROOT=Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030')


def recover(label):
    assert label=='R123EopOS', 'Only the explicitly audited interrupted capture'
    out=ROOT/('tile-admission-'+label)
    destination=out/'receipt.json';assert not destination.exists()
    restored=p.state();assert restored['status']=='restored' and restored['accessLease']=='restored'
    p.idle()
    deep=json.loads((ROOT/('own-'+label)/'receipt.json').read_text())
    owner=deep['owner']
    identity=(owner['pid'],owner['start'],owner['primaryCore'])
    assert identity==(restored['pid'],restored['start'],restored['primaryCore'])
    assert restored['closureProof']==dict(pid=owner['pid'],start=owner['start'])
    assert all(deep[key]==0 for key in ('recordExit','hardwareStatExit','traceExit','tracePullExit'))
    first_path=ROOT/('presenter-'+label+'FrameStart.json')
    last_path=ROOT/('presenter-'+label+'Admission.json')
    first=json.loads(first_path.read_text());last=json.loads(last_path.read_text())
    for snapshot in (first,last):
        assert identity==(snapshot['pid'],snapshot['start'],snapshot['core'])
        assert snapshot['noPointersFollowed'] and snapshot['noPause']
    assert first['fields']==last['fields'] and len(first['values'])<=24
    delta={key:last['values'][key]-first['values'][key] for key in first['values']}
    assert all(value>=0 for value in delta.values())
    lo=last['presentCounterBracket']['before']-first['presentCounterBracket']['after']
    hi=last['presentCounterBracket']['after']-first['presentCounterBracket']['before']
    assert 0<lo<=hi
    sources={}
    for path in (first_path,last_path,out/'before.png',out/'after-fps.png',out/'after.png',
                 out/'native-logcat.txt',out/'window/frame-metrics.json'):
        assert path.is_file() and path.stat().st_size>0
        sources[str(path)]=hashlib.sha256(path.read_bytes()).hexdigest()


    age=time.time()-(out/'before.png').stat().st_mtime
    assert age>210
    processes=p.D.call('shell','ps','-A','-o','ARGS').stdout.decode(errors='replace')
    assert not re.search(r'input[^\n]*swipe\s+185\s+205\s+185\s+205\s+180000',processes)
    draws=delta['graphics_pipeline_bundle_stats.selected_draws']
    passes=draws-delta['tile_batch_draws']+delta['tile_batch_groups']
    receipt=dict(owner=owner,diagnosticOnly=True,fpsClaim=False,decisionChanged=False,
        guardMilliseconds=180000,completed=True,guardReleased=True,closedAndRestored=True,
        recoveredAfterEnospc=True,
        recovery=dict(reason='Outer capture restoration stopped on full host volume after exact game closure',
            sources=sources,beforeImageAgeSeconds=age,exactClosedOwner=restored['closureProof'],
            guardAbsenceInventorySha256=hashlib.sha256(processes.encode()).hexdigest(),
            noNewGameRun=True,noNativeWaitVerdictInferred=True),
        counts={k:v for k,v in last['values'].items() if k.startswith('tile_admission_audit.')},
        programUploadDeltas={k:v for k,v in delta.items() if k.startswith('program_uploads.stats.')},
        attachmentTransitionDeltas={k:v for k,v in delta.items() if k.startswith('resident_attachment_')},
        logicalWorkPerPresent=dict(presentDeltaBounds=[lo,hi],draws=draws,
            groupedDraws=delta['tile_batch_draws'],groups=delta['tile_batch_groups'],
            drawPerPresentBounds=[draws/hi,draws/lo],renderPassEstimateBounds=[passes/hi,passes/lo],
            caveat='Asynchronous ledger estimate, not GPU time or direct render-pass count'))
    with destination.open('x') as stream:json.dump(receipt,stream,indent=2)
    print(json.dumps(dict(receipt=str(destination),recoveredAfterEnospc=True,
        identity=identity,logicalWorkPerPresent=receipt['logicalWorkPerPresent'])))


if __name__=='__main__':recover(sys.argv[1])
