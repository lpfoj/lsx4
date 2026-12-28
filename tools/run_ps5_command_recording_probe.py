"""Idle, bounded native recording microbenchmark, never a game FPS verdict."""
import hashlib
import json
from pathlib import Path
import sons_primary_parity_control as p
ROOT=Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030')
def main():
    p.idle();assert p.state()['status']=='restored'
    binary=ROOT/'command-recording-probe';digest=hashlib.sha256(binary.read_bytes()).hexdigest()
    remote='/data/local/tmp/lsx4-command-recording-probe-20261030'
    assert p.D.call('shell','test','-e',remote,check=False).returncode==1
    p.D.call('push',str(binary),remote)
    assert p.D.text('shell','sha256sum',remote).split()[0]==digest
    p.D.call('shell','chmod','700',remote)
    result=p.D.call('shell',remote,check=False)
    with (ROOT/'system-command-recording-probe.txt').open('xb') as stream:stream.write(result.stdout+result.stderr)
    with (ROOT/'system-command-recording-probe.json').open('x') as stream:
        json.dump(dict(exit=result.returncode,binarySha256=digest,
            sourceSha256=hashlib.sha256(Path('tools/ps5_vulkan_command_recording_probe.cpp').read_bytes()).hexdigest(),
            noQueueSubmission=True,noAppOrSettingsChange=True,cpuOnly=True,
            notGameplayOrMatchedClockProof=True),stream,indent=2)
    print(result.stdout.decode(errors='replace'));assert result.returncode==0,result.stderr.decode(errors='replace')
if __name__=='__main__':main()
