"""One read-only, ELF-proven inline numeric-array diagnostic, no heap/pointers."""
import hashlib,json,re,struct,subprocess,sys,time
from pathlib import Path
import sons_primary_parity_control as p

def main(label):
    assert label.isalnum()
    owner,maps=p.owned();candidate=Path(owner['nativeUpdate']['source'])
    verification=json.loads((candidate/'verification.json').read_text())
    linked=candidate/'liblsx4_executor_ps5_android.so.linked';raw=linked.read_bytes()
    assert hashlib.sha256(raw).hexdigest()==verification['linkedSha256']
    assert owner['primaryCore']==verification['ps5']
    assert raw[:6]==b'\x7fELF\x02\x01' and struct.unpack_from('<H',raw,18)[0]==183
    nm=Path(r'C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin/llvm-nm.exe')
    symbols=subprocess.check_output([str(nm),'-anCS',str(linked)],text=True)
    counts={'g_resident_buffer_flow_coverage':8,'g_resident_vertex_fetch_coverage':4,'g_cpu_vertex_fetch_coverage':4}
    rows=[r.split() for r in maps.splitlines()]
    bases=[int(r[0].split('-')[0],16) for r in rows if p.RUNTIME in r[-1] and
        r[4]==owner['inode'] and int(r[2],16)==0]
    assert len(bases)==1
    commands=[];fields={}
    for name,count in counts.items():
        found=re.findall(r'^([0-9a-f]+) ([0-9a-f]+) [bBdD] Lsx4::Ps5Desktop::\(anonymous namespace\)::'+name+r'$',symbols,re.M)
        assert len(found)==1 and int(found[0][1],16)==8*count
        address=bases[0]+int(found[0][0],16)
        assert address%8==0 and any(r[1].startswith('r') and int(r[0].split('-')[0],16)<=address and
            address+8*count<=int(r[0].split('-')[1],16) for r in rows)
        commands.append(f'dd if=/proc/{owner["pid"]}/mem bs=8 skip={address//8} count={count} status=none')
        fields[name]=dict(count=count,bytes=8*count,offset=int(found[0][0],16))
    start=time.monotonic()
    result=p.D.call('exec-out','run-as','app.lsx4.android','sh','-c',' && '.join(commands))
    assert len(result.stdout)==8*sum(counts.values())
    values={};at=0
    for name,count in counts.items():
        values[name]=list(struct.unpack_from('<'+'Q'*count,result.stdout,at));at+=8*count
    current,_=p.owned();assert (current['pid'],current['start'])==(owner['pid'],owner['start'])
    report=dict(owner=owner,linkedSha256=verification['linkedSha256'],fields=fields,values=values,
        readSeconds=time.monotonic()-start,asynchronousNumericSnapshot=True,noPointersFollowed=True,
        noPause=True,diagnosticOnly=True,fpsClaim=False)
    target=Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030')/('compute-coverage-'+label+'.json')
    with target.open('x') as stream:json.dump(report,stream,indent=2)
    print(json.dumps(dict(path=str(target),values=values,diagnosticOnly=True)))

if __name__=='__main__':main(sys.argv[1])
