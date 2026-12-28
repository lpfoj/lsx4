"""Idle-device read-only system ICD query, no logical device or settings writes."""
import hashlib
import json
from pathlib import Path
import sons_primary_parity_control as p

ROOT=Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030')
def main():
    p.idle()
    assert p.state()['status']=='restored'
    binary=ROOT/'feedback-capability-query'
    digest=hashlib.sha256(binary.read_bytes()).hexdigest()
    remote='/data/local/tmp/lsx4-feedback-capability-query-20261030'
    assert p.D.call('shell','test','-e',remote,check=False).returncode==1
    p.D.call('push',str(binary),remote)
    assert p.D.text('shell','sha256sum',remote).split()[0]==digest
    p.D.call('shell','chmod','700',remote)
    result=p.D.call('shell',remote,check=False)
    with (ROOT/'system-feedback-capability-query.txt').open('xb') as stream:
        stream.write(result.stdout+result.stderr)
    with (ROOT/'system-feedback-capability-query.json').open('x') as stream:
        json.dump(dict(exit=result.returncode,binarySha256=digest,
            sourceSha256=hashlib.sha256(Path('tools/ps5_vulkan_feedback_capability_query.cpp').read_bytes()).hexdigest(),
            readOnly=True,noLogicalDeviceCreated=True,noSettingsChanged=True,
            shellSystemIcdQueryNotAppDeviceEnablement=True),stream,indent=2)
    print(result.stdout.decode(errors='replace'))
    assert result.returncode==0,result.stderr.decode(errors='replace')
if __name__=='__main__':main()
