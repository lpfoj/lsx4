"""One normal same-UID NDK attach to an already reviewed stalled owned run.

No root, installer, security setting, expression execution, breakpoint or guest
write. The debugger stops the process briefly; this is NEVER an FPS recording.
The private socket and exact debug server are closed in finally.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
import sons_primary_parity_control as p

NDK=Path('C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/29.0.14206865')
LLVM=NDK/'toolchains/llvm/prebuilt/windows-x86_64'
SERVER=LLVM/'lib/clang/21/lib/linux/aarch64/lldb-server'
CLIENT=LLVM/'bin/lldb.cmd'
REMOTE='files/ps5-debug-r142-20261031/lldb-server'
PUBLIC='/data/local/tmp/lsx4-owned-ps5-r142-lldb-server'
ROOT=Path('D:/LProj/PetProj/artifacts/ps5-stall-20261031')

def prepare():
    p.D.physical()
    data=SERVER.read_bytes()
    assert data[:6]==b'\x7fELF\x02\x01' and int.from_bytes(data[18:20],'little')==183
    digest=hashlib.sha256(data).hexdigest()
    current=p.D.digest(REMOTE)
    if current is None:
        assert p.D.call('shell','test','-e',PUBLIC,check=False).returncode==1
        p.D.call('push',str(SERVER),PUBLIC)
        assert p.D.text('shell','sha256sum',PUBLIC).split()[0]==digest
        p.D.app('mkdir','-p','files/ps5-debug-r142-20261031')
        p.D.app('cp',PUBLIC,REMOTE)
        p.D.app('chmod','700',REMOTE)
    assert p.D.digest(REMOTE)==digest
    print('Original ARM64 NDK server staged inside test-app UID:',digest,flush=True)

def main(label):
    assert label.isalnum()
    owner,maps=p.owned()
    pid=str(owner['pid'])
    assert p.D.digest(REMOTE)==hashlib.sha256(SERVER.read_bytes()).hexdigest()
    ROOT.mkdir(exist_ok=True)
    out=ROOT/label;out.mkdir(exist_ok=False)
    (out/'owner.json').write_text(json.dumps(owner,indent=2))
    (out/'maps.txt').write_text(maps)
    sock=f'/data/user/0/app.lsx4.android/files/ps5-debug-r142-20261031/s-{pid}-{owner["start"]}'
    assert p.D.app('test','-e',sock,check=False).returncode==1
    forward=p.D.text('forward','tcp:0','localfilesystem:'+sock)
    assert forward.isdigit()
    server=None
    receipt=dict(owner=owner,normalSameUidAttach=True,noRoot=True,fpsClaim=False,port=int(forward))
    try:
        with (out/'server.txt').open('xb') as log:
            server=subprocess.Popen([*p.D.base,'shell','run-as','app.lsx4.android',REMOTE,
                'gdbserver','unix://'+sock,'--attach',pid],stdout=log,stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW)
            time.sleep(2)
            assert server.poll() is None,'Normal same-UID attach refused; see server.txt'
            linked=Path(owner['nativeUpdate']['source'])/'liblsx4_executor_ps5_android.so.linked'

            commands=out/'client.txt'
            commands.write_text('\n'.join([
                'settings set target.load-script-from-symbol-file false',
                'settings set symbols.enable-external-lookup false',
                'gdb-remote 127.0.0.1:'+forward,
                'target modules add "'+str(linked).replace('\\','/')+'"',
                'thread list','thread backtrace all -c 16','process detach','quit','']))
            with (out/'backtraces.txt').open('xb') as capture:
                result=subprocess.run([str(CLIENT),'--batch','--source',str(commands)],
                    stdout=capture,stderr=subprocess.STDOUT,timeout=50)
            receipt['clientExit']=result.returncode
            print('Normal debugger capture:',out,'exit',result.returncode,flush=True)
    finally:

        ps=p.D.text('shell','ps','-A','-o','PID,ARGS')
        for row in ps.splitlines()[1:]:
            fields=row.split(None,1)
            if len(fields)==2 and fields[0].isdigit() and REMOTE in fields[1] and sock in fields[1]:
                cmd=p.D.app('cat','/proc/'+fields[0]+'/cmdline',check=False)
                args=cmd.stdout.split(b'\0')
                if REMOTE.encode() in args and ('unix://'+sock).encode() in args and pid.encode() in args:
                    p.D.app('kill','-15',fields[0],check=False)
        if server is not None:
            try:server.wait(timeout=3)
            except subprocess.TimeoutExpired:server.terminate()
        p.D.call('forward','--remove','tcp:'+forward,check=False)
        receipt['forwardRemoved']=True
        (out/'receipt.json').write_text(json.dumps(receipt,indent=2))

if __name__=='__main__':
    if sys.argv[1]=='prepare':prepare()
    else:main(sys.argv[1])
