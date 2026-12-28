"""Offline nearest native callsites for OS/allocator/TLS CPU samples.

The sampled call chain locates the caller, not the precise kernel operation,
lock owner, blocked duration or causal frame loss. No raw-register profiling.
"""
import collections
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from analyze_ps5_deep_parity import ADDR


def main(folder):
    receipt=json.loads((folder/'receipt.json').read_text())
    assert receipt['mode']=='own'
    with (folder/'cpu.data').open('rb') as stream:
        assert hashlib.file_digest(stream,'sha256').hexdigest()==receipt['profileSha256']
    linked=Path(receipt['symbols'])
    proof=json.loads((linked.parent/'verification.json').read_text())
    assert hashlib.sha256(linked.read_bytes()).hexdigest()==proof['linkedSha256']
    counts=collections.defaultdict(collections.Counter)
    addresses=set()
    for block in (folder/'samples.txt').read_text().split('sample:')[1:]:
        name=re.search(r'^  thread_name: (.+)$',block,re.M)
        tid=re.search(r'^  thread_id: (\d+)\s*$',block,re.M)
        frames=re.findall(r'vaddr_in_file: ([0-9a-f]+)\s+file: ([^\n]+)\s+symbol: ([^\n]+)',block)
        if not name or not tid or not frames:continue
        leaf=frames[0][2].strip()
        if not any(s in leaf for s in ('syscall','mutex','tlsdesc','scudo::','mmap','ioctl','getenv','openat','faccessat')):continue
        own=[pc for pc,file,_ in frames if file.strip().endswith('/liblsx4_executor_ps5_android.so')]
        if not own:continue
        nearest=tuple(own[:3]);addresses.update(nearest)
        counts[(int(tid[1]),name[1].strip())][(leaf,nearest)]+=1
    names={};ordered=sorted(addresses)
    for at in range(0,len(ordered),120):
        batch=ordered[at:at+120]
        lines=subprocess.check_output([str(ADDR),'-Cf','-e',str(linked),*['0x'+pc for pc in batch]],text=True).splitlines()
        assert len(lines)==len(batch)*2
        names.update({pc:lines[i*2] for i,pc in enumerate(batch)})
    results=[]
    for (tid,name),sites in sorted(counts.items(),key=lambda row:sum(row[1].values()),reverse=True):
        results.append(dict(tid=tid,name=name,selectedSamples=sum(sites.values()),sites=[
            dict(samples=n,leaf=leaf,callers=[dict(address=pc,function=names[pc]) for pc in chain])
            for (leaf,chain),n in sites.most_common(35)]))
    result=dict(owner=receipt['owner'],core=receipt['core'],threads=results,
                note=__doc__.strip(),executableSha256=proof['linkedSha256'])
    with (folder/'native-sync-sites.json').open('x',encoding='utf-8') as stream:json.dump(result,stream,indent=2)
    for thread in results[:5]:
        print(thread['name'],thread['selectedSamples'])
        for site in thread['sites'][:8]:
            print(site['samples'],site['leaf'],[(r['address'],r['function'][:115]) for r in site['callers'][:2]])


if __name__=='__main__':main(Path(sys.argv[1]))
