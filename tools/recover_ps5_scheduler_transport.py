"""Recover only proven shell-CRLF capture mismatch, preserve rejected receipts."""
import hashlib,json,re
from pathlib import Path
import sons_primary_parity_control as p
def sha(raw):return hashlib.sha256(raw).hexdigest()
def main():
    p.idle();s=p.state();assert s['status']=='closed'
    c=s['hostSchedulerControl'];assert c['previous']==3 and c['selected']==0
    assert p.existing.prefs()==(p.ROOT/'settings-before.xml').read_bytes()
    captured=Path(c['profileBackup']).read_bytes()
    assert sha(captured)==c['originalProfileSha256'] and b'\r\n' in captured
    native_original=captured.replace(b'\r\n',b'\n')
    native_selected,count=re.subn(rb'(?m)^scheduler=3$',b'scheduler=0',native_original)
    assert count==1
    actual=p.D.call('exec-out','run-as','app.lsx4.android','cat',c['profile']).stdout
    assert actual==native_selected and sha(actual)==p.D.digest(c['profile'])


    backup=p.ROOT/'generated-profile-before-host-scheduler.native.ini'
    assert not backup.exists();backup.write_bytes(native_original)
    c['transportCorrection']=dict(originalCapturedProfile=str(c['profileBackup']),
        previousOriginalCaptureSha256=c['originalProfileSha256'],
        previousSelectedCaptureSha256=c['selectedProfileSha256'],
        cause='adb shell PTY converted LF to CRLF; exec-out proves native LF bytes',
        onlySemanticDifference='scheduler3-to0',nativeSelectedSha256=sha(actual))
    c['profileBackup']=str(backup);c['originalProfileSha256']=sha(native_original)
    c['selectedProfileSha256']=sha(native_selected);p.save(s)
    p.restore()
    assert p.D.digest(c['profile'])==sha(native_original)
    print('Exact original preference bytes, canonical generated profile, markers and app-ops restored')
if __name__=='__main__':main()
