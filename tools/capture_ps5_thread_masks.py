"""Read allowed CPU sets only, never taskset or any affinity/priority mutation."""
from pathlib import Path
import json,re,sys
import sons_primary_parity_control as p
ROOT=Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030')
def main(label):
    assert label.isalnum();owner,_=p.owned();pid=owner['pid']
    names=p.D.app('ls',f'/proc/{pid}/task').stdout.decode().split()
    assert 1<=len(names)<=200 and all(n.isdigit() for n in names)
    rows=[]
    for tid in names:
        raw=p.D.app('cat',f'/proc/{pid}/task/{tid}/status',check=False)
        if raw.returncode:continue
        text=raw.stdout.decode();fields={}
        for key in ('Name','Pid','Tgid','Cpus_allowed','Cpus_allowed_list'):
            m=re.search(r'^'+key+r':\s*(.*?)\s*$',text,re.M);assert m,key
            fields[key]=m[1]
        assert fields['Tgid']==str(pid) and fields['Pid']==tid
        rows.append(fields)
    current,_=p.owned();assert (current['pid'],current['start'])==(pid,owner['start'])
    profile=p.D.app('cat','files/lsx4-home/runtime-config/android-cpu-tuning-v1.ini').stdout.decode()
    report=dict(owner=owner,observations=rows,readOnly=True,profile=profile)
    with (ROOT/('thread-masks-'+label+'.json')).open('x') as stream:json.dump(report,stream,indent=2)
    print(json.dumps([r for r in rows if any(n in r['Name'] for n in ('ps5-command','ps4run-intent','Job.Worker','UnityGfx','FMOD'))],indent=2))
if __name__=='__main__':main(sys.argv[1])
