"""Same-core single-flag visual control, unchanged 20s FPS, bounded guard."""
import hashlib,json,subprocess,sys,time
from pathlib import Path
import sons_primary_parity_control as p

ROOT=Path(r'D:/LProj/PetProj/artifacts/ps5-deep-parity-20261030b')

def main(label):
    assert label.isalnum()
    owner,_=p.owned();out=ROOT/('visual-control-'+label);out.mkdir(exist_ok=False)
    harness=Path(r'D:/LProj/PetProj/tlou-gold-vivo-20261006/measure_tlou_window.py')
    receipt=dict(owner=owner,unchangedHarnessSha256=hashlib.sha256(harness.read_bytes()).hexdigest(),
                 imageReviewRequired=True,notMatchedClockParityEvidence=True)
    guard=subprocess.Popen([*p.D.base,'shell','input','swipe','185','205','185','205','90000'],
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        time.sleep(2)
        (out/'before.png').write_bytes(p.D.call('exec-out','screencap','-p').stdout)
        with (out/'measurement.txt').open('xb') as stream:
            subprocess.run([sys.executable,str(harness),'--out',str(out/'window'),'--seconds','20',
                '--target','10AG263F1B001HM'],stdout=stream,stderr=subprocess.STDOUT,check=True,timeout=70)
        (out/'after.png').write_bytes(p.D.call('exec-out','screencap','-p').stdout)
        guard.wait(timeout=95)
        p.owned()
        (out/'settled.png').write_bytes(p.D.call('exec-out','screencap','-p').stdout)
        receipt['completed']=True
    finally:
        guard.wait(timeout=100)
        receipt['guardReleased']=guard.returncode==0
        with (out/'receipt.json').open('x') as stream:json.dump(receipt,stream,indent=2)
        p.close();p.restore()
    print(str(out))

if __name__=='__main__':main(sys.argv[1])
