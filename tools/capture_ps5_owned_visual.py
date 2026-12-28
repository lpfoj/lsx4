"""Read-only owned visual on the data volume, without duplicating full logs."""
import json
from pathlib import Path
import sys
import sons_primary_parity_control as p

ROOT=Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030/visuals')

def main(label):
    assert label.isalnum();owner,_=p.owned();ROOT.mkdir(exist_ok=True)
    target=ROOT/(label+'.png');assert not target.exists()
    data=p.D.call('exec-out','screencap','-p').stdout
    assert data.startswith(b'\x89PNG\r\n\x1a\n')
    with target.open('xb') as stream:stream.write(data)
    with target.with_suffix('.json').open('x') as stream:
        json.dump(dict(owner=owner,image=str(target),notPerformanceEvidence=True),stream,indent=2)
    print(str(target))

if __name__=='__main__':main(sys.argv[1])
