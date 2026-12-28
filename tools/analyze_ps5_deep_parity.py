"""Offline CPU call-chain and active-thread clock analysis of pinned recordings."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import re
import subprocess
from perfetto.trace_processor import TraceProcessor, TraceProcessorConfig

BIN = Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-parity-profiler-20261030\v59.1\windows-amd64\trace_processor_shell.exe')
ADDR = Path(r'C:\Users\Litesav\AppData\Local\Android\Sdk\ndk\29.0.14206865\toolchains\llvm\prebuilt\windows-x86_64\bin\llvm-addr2line.exe')


def rows(processor, sql):
    return [dict(row.__dict__) for row in processor.query(sql)]


def analyze(folder,integrity_path=None):
    receipt = json.loads((folder / 'receipt.json').read_text())
    integrity=None
    if integrity_path is not None:
        integrity=json.loads(integrity_path.read_text())
        assert integrity['observedWindowLossFree'] and all(integrity['checks'].values())
        assert integrity['currentTraceSha256']==receipt['traceSha256']
    for filename, key in (('cpu.data', 'profileSha256'), ('schedule.perfetto-trace', 'traceSha256')):
        with (folder / filename).open('rb') as stream:
            assert hashlib.file_digest(stream, 'sha256').hexdigest() == receipt[key]
    symbols = Path(receipt['symbols'])
    dso = Path(receipt['symbols']).name if receipt['mode'] == 'reference' else 'liblsx4_executor_ps5_android.so'
    raw = (folder / 'samples.txt').read_text(encoding='utf-8')
    stacks = []
    addresses = set()
    for block in raw.split('sample:')[1:]:
        thread = re.search(r'^  thread_name: (.+)$', block, re.M)
        tid = re.search(r'^  thread_id: (\d+)\s*$', block, re.M)
        frames = re.findall(r'vaddr_in_file: ([0-9a-f]+)\s+file: ([^\n]+)\s+symbol: ([^\n]+)', block)
        if thread and tid and frames:
            stacks.append((thread[1].strip(), int(tid[1]), frames))
            addresses.update(addr for addr, file, _ in frames if file.strip().endswith('/' + dso))
    names, locations = {}, {}
    addresses = sorted(addresses)
    for first in range(0, len(addresses), 150):
        batch = addresses[first:first+150]
        resolved = subprocess.check_output([str(ADDR), '-C', '-f', '-e', str(symbols),
                                            *['0x'+addr for addr in batch]], timeout=45).decode().splitlines()
        assert len(resolved) == 2*len(batch)
        for index, addr in enumerate(batch):
            names[addr], locations[addr] = resolved[2*index:2*index+2]
    threads = {}
    for name, tid, frames in stacks:
        thread = threads.setdefault(tid, dict(name=name, samples=0, leaf=collections.Counter(),
            cumulative=collections.Counter(), external=collections.Counter()))
        resolved = [(names.get(addr, symbol.strip()) if file.strip().endswith('/'+dso)
                     else symbol.strip()) for addr, file, symbol in frames]
        thread['samples'] += 1
        thread['leaf'][resolved[0]] += 1
        thread['cumulative'].update(set(resolved))
        if not frames[0][1].strip().endswith('/'+dso):
            callers = [(addr, function) for (addr, file, _), function in zip(frames, resolved)
                       if file.strip().endswith('/'+dso) and not function.startswith('std::')]
            if callers:
                thread['external'][(resolved[0], *callers[0])] += 1
    cpu = []
    for tid, thread in sorted(threads.items(), key=lambda row: row[1]['samples'], reverse=True):
        cpu.append(dict(tid=tid, name=thread['name'], samples=thread['samples'],
            leaf=thread['leaf'].most_common(20), cumulative=thread['cumulative'].most_common(24),
            external=[dict(leaf=leaf, address=addr, function=function, source=locations[addr], samples=count)
                      for (leaf, addr, function), count in thread['external'].most_common(20)]))
    with TraceProcessor(trace=str(folder/'schedule.perfetto-trace'),
                        config=TraceProcessorConfig(bin_path=str(BIN), load_timeout=20)) as tp:
        pid = int(receipt['owner']['pid'])
        process = rows(tp, f'SELECT upid, pid, name FROM process WHERE pid={pid}')
        assert len(process) == 1
        upid = int(process[0]['upid'])
        bounds = rows(tp, '''WITH per_cpu AS (SELECT t.cpu,MIN(c.ts) AS first,MAX(c.ts) AS last
          FROM counter c JOIN cpu_counter_track t ON t.id=c.track_id WHERE t.name='cpufreq' GROUP BY t.cpu)
          SELECT MAX(first) AS lo,MIN(last) AS hi FROM per_cpu''')[0]
        lo, hi = int(bounds['lo']), int(bounds['hi'])
        if integrity is not None:
            observed_lo,observed_hi=integrity['usableClockBoundsNanoseconds']
            lo=max(lo,int(observed_lo));hi=min(hi,int(observed_hi))
            bounds.update(lo=lo,hi=hi)
        assert hi > lo
        schedule = rows(tp, f'''WITH freq AS (
          SELECT c.ts, LEAD(c.ts) OVER(PARTITION BY c.track_id ORDER BY c.ts)-c.ts AS dur,
                 t.cpu, c.value AS khz FROM counter c JOIN cpu_counter_track t ON t.id=c.track_id
          WHERE t.name='cpufreq'),
        work AS (SELECT MAX(s.ts,{lo}) AS ts,MIN(s.ts+s.dur,{hi})-MAX(s.ts,{lo}) AS dur,s.cpu,s.utid
                 FROM sched_slice s JOIN thread t USING(utid)
                 WHERE t.upid={upid} AND s.dur>0 AND s.ts<{hi} AND s.ts+s.dur>{lo}),
        costs AS (SELECT w.utid, SUM(MIN(w.ts+w.dur,f.ts+f.dur)-MAX(w.ts,f.ts)) AS covered_ns,
          SUM((MIN(w.ts+w.dur,f.ts+f.dur)-MAX(w.ts,f.ts))*f.khz) AS freq_ns_khz
          FROM work w JOIN freq f ON w.cpu=f.cpu AND f.dur>0 AND w.ts<f.ts+f.dur AND f.ts<w.ts+w.dur
          GROUP BY w.utid),
        total AS (SELECT utid,SUM(dur) AS cpu_ns,COUNT(*) AS slices FROM work GROUP BY utid)
        SELECT t.tid,t.name,total.cpu_ns/1e9 AS cpu_seconds,total.slices,
               costs.covered_ns*1.0/total.cpu_ns AS clock_coverage,
               costs.freq_ns_khz/costs.covered_ns/1e6 AS active_ghz,
               costs.freq_ns_khz/1e6 AS estimated_cycles
        FROM total JOIN thread t USING(utid) LEFT JOIN costs USING(utid) ORDER BY total.cpu_ns DESC''')
        states = rows(tp, f'''SELECT t.tid,t.name,s.state,s.io_wait,s.blocked_function,
          SUM(MIN(s.ts+s.dur,{hi})-MAX(s.ts,{lo}))/1e9 AS seconds,COUNT(*) AS intervals
          FROM thread_state s JOIN thread t USING(utid) WHERE t.upid={upid} AND s.dur>0 AND s.ts<{hi} AND s.ts+s.dur>{lo}
          GROUP BY s.utid,s.state,s.io_wait,s.blocked_function ORDER BY seconds DESC LIMIT 80''')
        critical_ids=','.join(str(int(r['tid'])) for r in schedule[:6])
        critical_states=rows(tp,f'''SELECT t.tid,t.name,s.state,s.io_wait,s.blocked_function,
          SUM(MIN(s.ts+s.dur,{hi})-MAX(s.ts,{lo}))/1e9 AS seconds,COUNT(*) AS intervals
          FROM thread_state s JOIN thread t USING(utid) WHERE t.upid={upid} AND t.tid IN ({critical_ids})
          AND s.dur>0 AND s.ts<{hi} AND s.ts+s.dur>{lo}
          GROUP BY s.utid,s.state,s.io_wait,s.blocked_function ORDER BY seconds DESC''')
        # sched_waking records attribution on the following runnable interval,


        critical_wakers=rows(tp,f'''WITH sleeping AS (
          SELECT s.*,LEAD(s.ts) OVER(PARTITION BY s.utid ORDER BY s.ts) AS next_ts,
            LEAD(s.state) OVER(PARTITION BY s.utid ORDER BY s.ts) AS next_state,
            LEAD(s.waker_utid) OVER(PARTITION BY s.utid ORDER BY s.ts) AS next_waker,
            LEAD(s.irq_context) OVER(PARTITION BY s.utid ORDER BY s.ts) AS next_irq
          FROM thread_state s JOIN thread t USING(utid)
          WHERE t.upid={upid} AND t.tid IN ({critical_ids}))
          SELECT t.tid,t.name,s.state,w.tid AS waker_tid,w.name AS waker_name,s.next_irq AS irq_context,
          SUM(MIN(s.ts+s.dur,{hi})-MAX(s.ts,{lo}))/1e9 AS seconds,COUNT(*) AS intervals
          FROM sleeping s JOIN thread t USING(utid) LEFT JOIN thread w ON w.utid=s.next_waker
          WHERE s.state='S' AND s.next_state='R' AND s.next_ts=s.ts+s.dur
          AND s.dur>0 AND s.ts<{hi} AND s.ts+s.dur>{lo}
          GROUP BY s.utid,s.state,s.next_waker,s.next_irq ORDER BY seconds DESC''')
        layers = rows(tp, f'''SELECT layer_name,COUNT(*) AS frames,COUNT(DISTINCT surface_frame_token) AS tokens,
                    (MAX(ts+dur)-MIN(ts+dur))/1e9 AS present_span_seconds,
                    (COUNT(DISTINCT surface_frame_token)-1)*1e9/(MAX(ts+dur)-MIN(ts+dur)) AS diagnostic_fps
                    FROM actual_frame_timeline_slice WHERE layer_name IS NOT NULL AND dur>0 AND ts+dur>={lo} AND ts+dur<{hi}
                    GROUP BY layer_name ORDER BY frames DESC''')
        trace_stats = rows(tp, "SELECT name,value FROM stats WHERE value>0 AND (severity!='info' OR name LIKE '%lost%' OR name LIKE '%overwrit%' OR name LIKE '%discard%')")
    result = dict(owner=receipt['owner'], mode=receipt['mode'], cpuSamples=cpu,
                  activeThreadClocks=schedule, threadStates=states, layers=layers,
                  criticalThreadStates=critical_states,criticalThreadWakers=critical_wakers,
                  traceErrors=trace_stats, clockWindow=dict(**bounds, seconds=(hi-lo)/1e9),
                  scheduleUsable=not trace_stats or (integrity is not None and
                      all(e['name']=='traced_chunks_discarded' and e['value']==integrity['current']['globalDiscarded'] for e in trace_stats)),
                  interiorWindowIntegrity=integrity,
                  note='CPU samples and active-clock estimates, not GPU time. Diagnostic frame rate is instrumented, not FPS acceptance. Initial/final uncovered frequency edges excluded identically.')
    output = folder/('analysis-streamed-window.json' if integrity is not None else 'analysis-active-window.json')
    with output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2)
    print(json.dumps(dict(path=str(output), threads=[dict(tid=r['tid'],name=r['name'],
        samples=r['samples'],leaf=[(n[:150],c) for n,c in r['leaf'][:4]]) for r in cpu[:5]],
        activeClocks=schedule[:5], layers=[r for r in layers if 'app.lsx4' in r['layer_name']],
        traceErrors=trace_stats), ensure_ascii=False), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--integrity',type=Path)
    args=parser.parse_args()
    analyze(args.folder,args.integrity)
