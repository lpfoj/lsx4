"""Offline, exact-ELF function attribution without a native symbolizer process.

Function ranges are used only for the recorded native image. Unknown addresses,
unwind loss and external leaves remain unknown; no source-line or GPU claim.
"""
import bisect
import collections
import hashlib
import json
from pathlib import Path
import re
import sys
from elftools.elf.elffile import ELFFile


def main(folder):
    receipt=json.loads((folder/'receipt.json').read_text(encoding='utf-8'))
    assert receipt['mode']=='own'
    symbols=Path(receipt['symbols'])
    candidate=json.loads((symbols.parent/'verification.json').read_text())
    with symbols.open('rb') as stream:
        linked_hash=hashlib.file_digest(stream,'sha256').hexdigest()
    assert linked_hash==candidate['linkedSha256']
    assert receipt['core']==candidate['ps5']
    with (folder/'cpu.data').open('rb') as stream:
        assert hashlib.file_digest(stream,'sha256').hexdigest()==receipt['profileSha256']
    functions={}
    with symbols.open('rb') as stream:
        elf=ELFFile(stream)
        assert elf.elfclass==64 and elf.little_endian and elf.header['e_machine']=='EM_AARCH64'
        table=elf.get_section_by_name('.symtab')
        assert table is not None
        for symbol in table.iter_symbols():
            if symbol['st_info']['type']!='STT_FUNC' or not symbol['st_size']:
                continue
            begin=int(symbol['st_value']);size=int(symbol['st_size'])


            row=functions.setdefault(begin,dict(end=begin+size,names=[]))
            row['end']=max(row['end'],begin+size)
            row['names'].append(symbol.name)
    starts=sorted(functions)
    assert starts
    def resolve(address):
        at=bisect.bisect_right(starts,int(address,16))-1
        if at<0:return 'UNRESOLVED:'+address
        row=functions[starts[at]]
        if int(address,16)>=row['end']:return 'UNRESOLVED:'+address
        return ' | '.join(sorted(set(row['names'])))
    threads={}
    for block in (folder/'samples.txt').read_text(encoding='utf-8').split('sample:')[1:]:
        thread=re.search(r'^  thread_name: (.+)$',block,re.M)
        tid=re.search(r'^  thread_id: (\d+)\s*$',block,re.M)
        frames=re.findall(r'vaddr_in_file: ([0-9a-f]+)\s+file: ([^\n]+)\s+symbol: ([^\n]+)',block)
        if not thread or not tid or not frames:continue
        row=threads.setdefault((int(tid[1]),thread[1].strip()),dict(samples=0,
            leaf=collections.Counter(),inclusive=collections.Counter(),external=collections.Counter(),
            callers=collections.Counter()))
        names=[resolve(pc) if file.strip().endswith('/liblsx4_executor_ps5_android.so') else name.strip()
               for pc,file,name in frames]
        row['samples']+=1
        row['leaf'][names[0]]+=1
        row['inclusive'].update(set(names))
        project=[name for name,(_,file,_) in zip(names,frames)
                 if file.strip().endswith('/liblsx4_executor_ps5_android.so')
                 and not name.startswith(('_ZNSt','_ZNKSt','_Zn','_Zd'))]
        if project:row['callers'][(names[0],*project[:2])]+=1
        if not frames[0][1].strip().endswith('/liblsx4_executor_ps5_android.so'):
            first=next((resolve(pc) for pc,file,_ in frames
                if file.strip().endswith('/liblsx4_executor_ps5_android.so')),None)
            if first:row['external'][(names[0],first)]+=1
    report=dict(owner=receipt['owner'],linkedSha256=linked_hash,
        profileSha256=receipt['profileSha256'],nativeSymbolCount=len(starts),
        note='Inclusive CPU samples overlap. No GPU, wall-time, source-line or FPS attribution.',threads=[])
    for (tid,name),row in sorted(threads.items(),key=lambda item:item[1]['samples'],reverse=True):
        report['threads'].append(dict(tid=tid,name=name,samples=row['samples'],
            leaf=row['leaf'].most_common(35),inclusive=row['inclusive'].most_common(50),
            external=[dict(leaf=leaf,caller=caller,samples=count)
                for (leaf,caller),count in row['external'].most_common(40)],
            projectCallers=[dict(stack=stack,samples=count)
                for stack,count in row['callers'].most_common(90)]))
    with (folder/'elf-function-samples.json').open('x',encoding='utf-8') as stream:
        json.dump(report,stream,indent=2)
    for row in report['threads'][:5]:
        print(row['name'],row['tid'],row['samples'])
        for name,count in row['inclusive'][:14]:print(count,name[:240])
    return report


if __name__=='__main__':main(Path(sys.argv[1]))
