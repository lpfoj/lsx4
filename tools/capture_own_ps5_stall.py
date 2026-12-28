"""Bounded normal same-UID proc diagnostics, no signals or memory mutations."""
import json
import sys
from pathlib import Path
import sons_primary_parity_control as p

def main(label):
    assert label.isalnum()
    owner,_=p.owned()
    pid=str(owner['pid'])
    out=p.ROOT/('stall-'+label)
    out.mkdir(exist_ok=False)
    listing=p.D.app('ls','/proc/'+pid+'/task').stdout.decode().split()
    assert 0<len(listing)<=512 and all(t.isdigit() for t in listing)
    rows=[]
    for tid in listing:
        base=f'/proc/{pid}/task/{tid}/'
        name=p.D.app('cat',base+'comm',check=False).stdout.decode(errors='replace').strip()
        if name not in ('ps5-command','UnityGfxDeviceW','ps4run-intent-a','Gfx Task Execut'):
            continue
        row=dict(tid=int(tid),name=name)
        for field in ('stat','status','wchan','syscall'):
            result=p.D.app('cat',base+field,check=False)
            row[field]=dict(exit=result.returncode,text=(result.stdout+result.stderr).decode(errors='replace'))
        rows.append(row)


    result=dict(owner=owner,threads=rows,readOnly=True,ownerStillLive=False)
    (out/'threads.json').write_text(json.dumps(result,indent=2))
    try:
        p.owned()
        result['ownerStillLive']=True
    finally:
        (out/'threads.json').write_text(json.dumps(result,indent=2))
    print(json.dumps(dict(path=str(out),threads=rows),indent=2))

if __name__=='__main__':main(sys.argv[1])
