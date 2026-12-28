"""Bounded diagnostic capture, deliberately no FPS/performance acceptance."""
import json
import subprocess
import sys
import time
import capture_ps5_deep_parity as deep
import sons_primary_parity_control as p


def main(label):
    assert label.isalnum()
    owner,_=p.owned()
    target=deep.reference.ROOT/('diagnostic-own-'+label+'.json')
    assert not target.exists()
    guard=subprocess.Popen([*p.D.base,'shell','input','swipe','185','205','185','205','90000'],
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
    began=time.monotonic()
    receipt=dict(owner=owner,notFpsAcceptance=True,sceneVerified=False,frequency=999)
    try:
        p.begin_input_watch();time.sleep(3)
        deep.capture('own',label,999)
        receipt['captured']=True
    finally:
        guard.wait(timeout=max(1,105-(time.monotonic()-began)))
        receipt['guardReleased']=guard.returncode==0
        target.write_text(json.dumps(receipt,indent=2),encoding='utf-8')
        p.close();p.restore()


if __name__=='__main__':main(sys.argv[1])
