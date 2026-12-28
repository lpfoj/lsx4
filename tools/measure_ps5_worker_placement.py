"""One same-core ABBA combat control; no clock, privilege, setting or APK edits."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time
import capture_ps5_deep_parity as deep
import sons_primary_parity_control as p

ROOT=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b')
HARNESS=Path(r'D:/LProj/PetProj/tlou-gold-vivo-20261006/measure_tlou_window.py')

def main(label):
    assert label.isalnum()
    owner,_=p.owned();pid=owner['pid'];root=ROOT/('placement-'+label);root.mkdir(exist_ok=False)
    deep.reference.ROOT=ROOT
    def same():
        raw=p.D.app('cat',f'/proc/{pid}/stat').stdout.decode()
        assert raw.rsplit(') ',1)[1].split()[19]==owner['start']
    def status(tid):
        same()
        result=p.D.app('cat',f'/proc/{pid}/task/{tid}/status',check=False)
        if result.returncode:return None
        text=result.stdout.decode()
        row={name:re.search(r'^'+name+r':\s*(.+)$',text,re.M)[1].strip()
             for name in ('Name','Tgid','Pid','Cpus_allowed','Cpus_allowed_list')}
        assert int(row['Tgid'])==pid and int(row['Pid'])==tid
        row['mask']=int(row['Cpus_allowed'].replace(',',''),16)
        raw=p.D.app('cat',f'/proc/{pid}/task/{tid}/stat').stdout.decode()
        row['start']=raw.rsplit(') ',1)[1].split()[19]
        return row
    tids=p.D.app('ls',f'/proc/{pid}/task').stdout.decode().split()
    selected={}

    raw=p.D.app('cat',*[f'/proc/{pid}/task/{tid}/status' for tid in tids]).stdout.decode()
    for block in re.split(r'(?=^Name:)',raw,flags=re.M):
        if not block.strip():continue
        name=re.search(r'^Name:\s*(.+)$',block,re.M)[1].strip()
        if name.startswith(('UnityGfx','Job.Worker','FMOD mixer')):
            tid=int(re.search(r'^Pid:[ \t]*(\d+)[ \t\r]*$',block,re.M)[1])
            row=status(tid)
            if row:selected[tid]=row


    assert 2<=len(selected)<=16 and any(r['Name'].startswith('UnityGfx') for r in selected.values())
    allowed=status(pid)['mask']
    assert allowed and all(row['mask']&~allowed==0 for row in selected.values())
    receipt=dict(owner=owner,selected=selected,allowedMask=hex(allowed),windows=[],changed=[],
        harness=str(HARNESS),harnessSha256=hashlib.sha256(HARNESS.read_bytes()).hexdigest(),
        harnessChanges=[],clockOrSecurityChanges=False,profileSeparateFromFps=True)
    def save():
        (root/'receipt.json').write_text(json.dumps(receipt,indent=2))
    def placement(wide):
        for tid,before in selected.items():
            now=status(tid)
            if now is None:continue
            assert now['start']==before['start'],'Thread identity changed, no write'
            target=allowed if wide else before['mask']
            expected=before['mask'] if wide else allowed
            assert now['mask']==expected,'External placement change, do not overwrite'
            if target==now['mask']:continue


            result=p.D.app('taskset','-p',format(target,'x'),str(tid),check=False)
            receipt['changed'].append(dict(tid=tid,start=before['start'],target=hex(target),exit=result.returncode))
            save();assert result.returncode==0,result.stderr.decode(errors='replace')
            assert status(tid)['mask']==target
    def window(name):
        same();dest=root/name;dest.mkdir(exist_ok=False)
        (dest/'before.png').write_bytes(p.D.call('exec-out','screencap','-p').stdout)
        with (dest/'measurement.txt').open('xb') as output:
            subprocess.run([__import__('sys').executable,str(HARNESS),'--out',str(dest/'window'),
                '--seconds','20','--target','10AG263F1B001HM'],stdout=output,stderr=subprocess.STDOUT,
                timeout=90,check=True)
        (dest/'after.png').write_bytes(p.D.call('exec-out','screencap','-p').stdout)
        same();metric=json.loads((dest/'window/frame-metrics.json').read_text())
        receipt['windows'].append(dict(name=name,fps=metric['layer']['aggregateReportedFps'],
            drops=metric['layer']['droppedFrames'],sceneVerified=False))
        save();print(json.dumps(receipt['windows'][-1]),flush=True)
    save();guard=None;began=time.monotonic();wide=False
    try:
        guard=subprocess.Popen([*p.D.base,'shell','input','swipe','185','205','185','205','250000'],
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        p.begin_input_watch();time.sleep(3)
        window('A1Original')
        placement(True);wide=True;time.sleep(2)
        window('B1WorkersAllowed');window('B2WorkersAllowed')
        deep.capture('own',label+'Wide',99)
        placement(False);wide=False;time.sleep(2)
        window('A2Original')
        deep.capture('own',label+'Original',999)
        import capture_ps5_presenter_counters as counters
        counters.LAYOUT=counters.LAYOUT.with_name('presenter-layout-R92')
        counters.read(label+'Before');time.sleep(8);counters.read(label+'After')
        p.begin_stage_accounting();time.sleep(12)
        subprocess.run([__import__('sys').executable,str(Path(__file__).with_name('inspect_own_ps5_stages.py')),
                        label],check=True,timeout=60)
        receipt['completed']=True;save()
    finally:
        if wide:

            placement(False);wide=False
        if guard:
            guard.wait(timeout=max(1,265-(time.monotonic()-began)))
            receipt['guardReleased']=guard.returncode==0;save()
        p.close();p.restore()

if __name__=='__main__':main(__import__('sys').argv[1])
