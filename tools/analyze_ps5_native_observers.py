"""Resolve bounded own-core observer call chains, never infer FPS or GPU cost."""
import collections
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys


def analyze(folder):
    receipt=json.loads((folder/'receipt.json').read_text())
    assert receipt['completed'] and receipt['closedAndRestored'] and receipt['guardReleased']
    owner=receipt['owner']
    candidate=Path(owner['nativeUpdate']['source'])
    verification=json.loads((candidate/'verification.json').read_text())
    linked=candidate/'liblsx4_executor_ps5_android.so.linked'
    raw=linked.read_bytes()
    assert hashlib.sha256(raw).hexdigest()==verification['linkedSha256']
    assert verification['ps5']==owner['primaryCore']
    assert raw[:6]==b'\x7fELF\x02\x01' and struct.unpack_from('<H',raw,18)[0]==183
    log=(folder/'native-logcat.txt').read_bytes()
    records=[]
    pattern=r'native-observer-stack event=(\d+) cohorts=(\d+) commands=(\d+) core-return-pcs=([0-9a-f,]+) observational-only=1'
    for match in re.finditer(pattern,log.decode(errors='replace')):
        event,cohorts,commands=(int(match[i]) for i in range(1,4))
        pcs=tuple(int(pc,16) for pc in match[4].split(',') if pc)
        assert event%4==0 and event//4<128 and pcs and all(pc>=4 and pc%4==0 for pc in pcs)
        records.append(dict(event=event,cohorts=cohorts,commands=commands,returnPcs=pcs))
    assert 0<len(records)<=128 and len({r['event'] for r in records})==len(records)
    pcs=sorted({pc for row in records for pc in row['returnPcs']})
    resolver=Path(r'C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin/llvm-addr2line.exe')

    output=subprocess.check_output([str(resolver),'-f','-C','-e',str(linked),*[hex(pc-4) for pc in pcs]],text=True).splitlines()
    assert len(output)==2*len(pcs)
    symbols={pc:dict(function=output[i*2],location=output[i*2+1]) for i,pc in enumerate(pcs)}
    ignored=('Gen5NoteNativeObserverStack','Gen5NativeSubmissionBatch',
             'Gen5QueuedVulkanFence','Gen5QueuedProducer::AwaitRetirement')
    counts=collections.Counter()
    for row in records:
        row['stack']=[symbols[pc] for pc in row['returnPcs']]
        caller=next((r['function'] for r in row['stack'] if not any(s in r['function'] for s in ignored)),'unresolved')
        row['firstResolvedObserver']=caller
        counts[caller]+=1
    result=dict(owner=owner,nativeLogSha256=hashlib.sha256(log).hexdigest(),
        linkedSha256=verification['linkedSha256'],sampleEvery=4,maximumRecords=128,
        records=records,observedCallers=counts.most_common(),fpsClaim=False,
        gpuTimeClaim=False,optimizationProven=False,
        limitations=['Separate eight-second instrumented window only.',
            'Sampling and the fixed cap do not describe every flush or its duration.',
            'Inlining and tail calls can hide intermediate callers.',
            'A caller proves the observed request path, not that its dependency may be removed.'])
    destination=folder/'native-observer-callers.json'
    with destination.open('x') as stream:json.dump(result,stream,indent=2)
    print(json.dumps(dict(path=str(destination),records=len(records),uniquePcs=len(pcs),
        callers=[dict(function=name[:220],observations=count) for name,count in counts.most_common(12)],fpsClaim=False)))


if __name__=='__main__':analyze(Path(sys.argv[1]))
