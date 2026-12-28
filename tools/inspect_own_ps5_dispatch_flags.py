"""Read only exact ELF-owned dispatch flags, outside performance windows."""
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import sons_primary_parity_control as p


def inspect(label):
    assert label.isalnum()
    owner,maps=p.owned()
    linked=Path(owner['nativeUpdate']['source'])/'liblsx4_executor_ps5_android.so.linked'
    receipt=json.loads(linked.with_name('verification.json').read_text())
    raw=linked.read_bytes()
    assert hashlib.sha256(raw).hexdigest()==receipt['linkedSha256']
    assert raw[:6]==b'\x7fELF\x02\x01' and struct.unpack_from('<H',raw,16)[0]==3
    phoff=struct.unpack_from('<Q',raw,32)[0];step,count=struct.unpack_from('<HH',raw,54)
    loads=[struct.unpack_from('<IIQQQQQQ',raw,phoff+i*step) for i in range(count)
           if struct.unpack_from('<I',raw,phoff+i*step)[0]==1]
    assert min(v[2] for v in loads)==min(v[3] for v in loads)==0
    rows=[r.split() for r in maps.splitlines()]
    origins=[int(r[0].split('-')[0],16) for r in rows if p.RUNTIME in r[-1] and
             r[4]==owner['inode'] and int(r[2],16)==0]
    assert len(origins)==1
    nm=Path(r'C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin/llvm-nm.exe')
    symbols=subprocess.check_output([str(nm),'-anCS',str(linked)],text=True)
    symbols=re.findall(r'^([0-9a-f]+) ([0-9a-f]+) [bBdD] (.+)$',symbols,re.M)
    flags={
        'GuestCopyLeaseEnabled()::amortized':1,
        'GuestCopyLeaseEnabled()::enabled':1,
        'GpuGuestMemoryContext::AgcHleDispatchSelected()::selected':4,
        'GpuGuestMemoryContext::ThreadHleDispatchSelected()::selected':4,
        '::g_hle_counts_enabled':1,
    }
    result={}
    for suffix,size in flags.items():


        found=[r for r in symbols if r[2].removesuffix(' (.0)').endswith(suffix)]
        assert len(found)==1,(suffix,found)
        offset,actual,name=found[0];assert int(actual,16)==size
        address=origins[0]+int(offset,16)
        assert any(r[1].startswith('r') and int(r[0].split('-')[0],16)<=address and
                   address+size<=int(r[0].split('-')[1],16) for r in rows)
        read=p.D.call('exec-out','run-as','app.lsx4.android','dd',
            'if=/proc/'+str(owner['pid'])+'/mem','bs=1','skip='+str(address),
            'count='+str(size),'status=none',check=False)
        assert read.returncode==0 and len(read.stdout)==size,read.stderr.decode(errors='replace')
        result[suffix]=dict(symbol=name,value=int.from_bytes(read.stdout,'little'),bytes=size)
    current,_=p.owned();assert (current['pid'],current['start'])==(owner['pid'],owner['start'])
    report=dict(pid=owner['pid'],start=owner['start'],core=owner['primaryCore'],
        linkedSha256=receipt['linkedSha256'],method='ordinary-same-uid-read-only-no-pause-no-injection',flags=result)
    with (p.ROOT/('dispatch-flags-'+label+'.json')).open('x') as output:json.dump(report,output,indent=2)
    print(json.dumps(report,indent=2))


if __name__=='__main__':inspect(sys.argv[1])
