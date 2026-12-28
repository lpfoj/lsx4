"""Offline sampled native allocation attribution, never a gameplay/FPS verdict."""
import argparse
import json
from pathlib import Path
import subprocess
from perfetto.trace_processor import TraceProcessor, TraceProcessorConfig

BIN = Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-parity-profiler-20261030/v59.1/windows-amd64/trace_processor_shell.exe')
ADDR = Path(r'C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin/llvm-addr2line.exe')


def main(folder):
    receipt = json.loads((folder/'receipt.json').read_text())
    owner = receipt['owner']
    elf = Path(owner['nativeUpdate']['source'])/'liblsx4_executor_ps5_android.so.linked'
    def rows(tp, query): return [row.__dict__ for row in tp.query(query)]
    with TraceProcessor(trace=str(folder/'heap.perfetto-trace'),
                        config=TraceProcessorConfig(bin_path=str(BIN), load_timeout=30)) as tp:
        process = rows(tp, 'SELECT upid,pid,name FROM process WHERE pid='+str(owner['pid']))
        upids = [p['upid'] for p in process]
        allocations = rows(tp, '''SELECT callsite_id,upid,heap_name,
            SUM(CASE WHEN count>0 THEN count ELSE 0 END) allocated_count,
            SUM(CASE WHEN size>0 THEN size ELSE 0 END) allocated_bytes,
            SUM(size) retained_bytes,COUNT(*) rows,MIN(ts) begin_ts,MAX(ts) end_ts
            FROM heap_profile_allocation GROUP BY callsite_id,upid,heap_name''')
        allocations = [a for a in allocations if a['upid'] in upids]
        sites = {r['id']:r for r in rows(tp, 'SELECT * FROM stack_profile_callsite')}
        frames = {r['id']:r for r in rows(tp, '''SELECT f.*,m.name mapping_name,m.build_id,
            m.start_offset,m.exact_offset,m.load_bias FROM stack_profile_frame f
            JOIN stack_profile_mapping m ON m.id=f.mapping''')}
        stats = rows(tp, "SELECT name,value,severity FROM stats WHERE value>0 AND (name LIKE '%heap%' OR severity!='info')")
    selected = sorted(allocations, key=lambda a:a['allocated_bytes'], reverse=True)[:35]
    by_count = sorted(allocations, key=lambda a:a['allocated_count'], reverse=True)[:35]
    chosen = {a['callsite_id'] for a in selected+by_count}
    chains = {}
    pcs = set()
    for original in chosen:
        site = original
        chain = []
        while site is not None and site in sites:
            row = sites[site]
            assert len(chain) < 256
            frame = frames[row['frame_id']]
            chain.append(dict(frame))
            if frame['mapping_name'].endswith('/liblsx4_executor_ps5_android.so'):
                pcs.add(frame['rel_pc'])
            site = row['parent_id']
        chains[original] = chain
    names = {}
    ordered = sorted(pcs)
    for first in range(0, len(ordered), 100):
        batch = ordered[first:first+100]
        text = subprocess.check_output([str(ADDR), '-Cf', '-e', str(elf), *[hex(p) for p in batch]], text=True).splitlines()
        assert len(text) == len(batch)*2
        names.update({p:text[i*2] for i,p in enumerate(batch)})
    for chain in chains.values():
        for frame in chain:
            if frame['mapping_name'].endswith('/liblsx4_executor_ps5_android.so'):
                frame['resolved'] = names[frame['rel_pc']]
            frame['rel_pc_hex'] = hex(frame['rel_pc'])
    for a in selected+by_count:
        a['frames'] = chains[a['callsite_id']]
    result = dict(owner=owner, sampleRows=sum(a['rows'] for a in allocations),
        allocatedCount=sum(a['allocated_count'] for a in allocations),
        allocatedBytes=sum(a['allocated_bytes'] for a in allocations),
        processes=process, stats=stats, topBytes=selected, topCount=by_count,
        note='Sampled allocation traffic and stacks, not CPU duration or FPS; positive deltas aggregated across dumps.')
    with (folder/'heap-analysis.json').open('x') as stream: json.dump(result, stream, indent=2)
    print(json.dumps({k:v for k,v in result.items() if k not in ('owner','topBytes','topCount')}, indent=2))
    for group in ('topBytes','topCount'):
        print(group)
        for a in result[group][:12]:
            own = [(f['resolved'][:160],f['rel_pc_hex']) for f in a['frames'] if f.get('resolved')]
            print(a['allocated_bytes'],a['allocated_count'],own[:4])


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('folder',type=Path)
    main(parser.parse_args().folder)
