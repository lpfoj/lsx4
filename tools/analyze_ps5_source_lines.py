"""Source attribution only after exact executable/function identity proof."""
import collections,hashlib,json,re,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SYMBOLS=Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030/R82-line-symbolsv2')
ADDR=Path(r'C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin/llvm-addr2line.exe')

def main(folder):
    receipt=json.loads((folder/'receipt.json').read_text())
    proof=json.loads((SYMBOLS/'verification.json').read_text())
    assert proof['attributionAllowed'] and proof['allFunctionAddressesAndSizesMatch'] and not proof['deployed']
    original=Path(receipt['symbols']);elf=Path(proof.get('symbolsPath',str(SYMBOLS/original.name)))
    assert hashlib.sha256(original.read_bytes()).hexdigest()==proof['originalLinkedSha256']
    assert hashlib.sha256(elf.read_bytes()).hexdigest()==proof['symbolsSha256']
    inputs=json.loads((original.parent/'source-inputs-after.json').read_text())
    raw=(folder/'samples.txt').read_text()
    samples=[];addresses=set()
    for block in raw.split('sample:')[1:]:
        name=re.search(r'^  thread_name: (.+)$',block,re.M)
        tid=re.search(r'^  thread_id: (\d+)\s*$',block,re.M)
        frames=re.findall(r'vaddr_in_file: ([0-9a-f]+)\s+file: ([^\n]+)\s+symbol: ([^\n]+)',block)
        if not name or not tid or not frames:continue
        owned=[(pc,sym.strip()) for pc,file,sym in frames if file.strip().endswith('/liblsx4_executor_ps5_android.so')]
        samples.append((int(tid[1]),name[1].strip(),owned))
        addresses.update(pc for pc,_ in owned)
    resolved={};ordered=sorted(addresses)
    for start in range(0,len(ordered),100):
        batch=ordered[start:start+100]
        text=subprocess.check_output([str(ADDR),'-aCfi','-e',str(elf),*['0x'+pc for pc in batch]],text=True,timeout=45)
        blocks=re.split(r'(?m)^(0x[0-9a-f]+)\s*\n',text)
        for at in range(1,len(blocks),2):
            pc=int(blocks[at],16);lines=blocks[at+1].splitlines()
            assert len(lines)%2==0,(hex(pc),lines)
            resolved[pc]=list(zip(lines[::2],lines[1::2]))
    totals=collections.Counter();counts=collections.defaultdict(collections.Counter)
    line_totals=collections.defaultdict(collections.Counter)
    for tid,name,owned in samples:
        totals[(tid,name)]+=1
        for pc,_ in owned:
            candidates=[(function,location) for function,location in resolved[int(pc,16)]
                        if '/src/executor/' in location.replace('\\','/')]
            if candidates:
                function,location=candidates[0]
                counts[(tid,name)][(location,function,pc)]+=1
                line_totals[(tid,name)][(location,function)]+=1
                break
    results=[]
    for key,total in totals.most_common():
        selected=[]
        for (location,function,pc),count in counts[key].most_common(45):
            context=None
            match=re.match(r'(.+?):(\d+)(?::\d+)?$',location)
            if match:
                file=Path(match[1]);line=int(match[2])
                try:relative=file.relative_to(ROOT).as_posix()
                except ValueError:relative=None
                if relative in inputs and hashlib.sha256(file.read_bytes()).hexdigest()==inputs[relative]:
                    lines=file.read_text().splitlines();context=lines[line-1].strip() if 0<line<=len(lines) else None
            selected.append(dict(location=location,function=function,address=pc,samples=count,source=context))
        grouped=[dict(location=k[0],function=k[1],samples=n) for k,n in line_totals[key].most_common(350)]
        results.append(dict(tid=key[0],name=key[1],samples=total,attributed=sum(counts[key].values()),top=selected,
                            aggregatedSourceLines=grouped))
    report=dict(symbolProof=proof,threads=results,note='CPU-only samples, innermost project source location; not elapsed/GPU/FPS attribution.')
    with (folder/globals().get('OUTPUT_NAME','source-lines.json')).open('x') as stream:json.dump(report,stream,indent=2)
    for thread in results[:5]:
        print(thread['name'],thread['samples'],'attributed',thread['attributed'])
        for row in thread['top'][:18]:print(row['samples'],row['location'],row['source'])
if __name__=='__main__':main(Path(sys.argv[1]))
