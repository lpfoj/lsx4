"""Same active-clock integration for the ordinary reference system trace.

No CPU sampling permission workaround. A trace error remains explicit, and GPU
frequency is not inferred from CPU clocks or a parent's UI frame timeline.
"""
import hashlib
import json
from pathlib import Path
import sys
from perfetto.trace_processor import TraceProcessor,TraceProcessorConfig
from analyze_ps5_deep_parity import BIN,rows

def main(folder):
    receipt=json.loads((folder/'receipt.json').read_text())
    trace=folder/'schedule.perfetto-trace'
    with trace.open('rb') as stream:assert hashlib.file_digest(stream,'sha256').hexdigest()==receipt['traceSha256']
    with TraceProcessor(trace=str(trace),config=TraceProcessorConfig(bin_path=str(BIN),load_timeout=30)) as tp:
        process=rows(tp,f"SELECT upid FROM process WHERE pid={int(receipt['owner']['pid'])}")
        assert len(process)==1;upid=int(process[0]['upid'])
        bounds=rows(tp,"""WITH per_cpu AS (SELECT t.cpu,MIN(c.ts) first,MAX(c.ts) last
          FROM counter c JOIN cpu_counter_track t ON t.id=c.track_id WHERE t.name='cpufreq' GROUP BY t.cpu)
          SELECT MAX(first) lo,MIN(last) hi FROM per_cpu""")[0]
        lo,hi=int(bounds['lo']),int(bounds['hi']);assert hi>lo
        clocks=rows(tp,f"""WITH freq AS (
          SELECT c.ts,LEAD(c.ts) OVER(PARTITION BY c.track_id ORDER BY c.ts)-c.ts dur,
                 t.cpu,c.value khz FROM counter c JOIN cpu_counter_track t ON t.id=c.track_id WHERE t.name='cpufreq'),
        work AS (SELECT MAX(s.ts,{lo}) ts,MIN(s.ts+s.dur,{hi})-MAX(s.ts,{lo}) dur,s.cpu,s.utid
          FROM sched_slice s JOIN thread t USING(utid) WHERE t.upid={upid}
          AND s.dur>0 AND s.ts<{hi} AND s.ts+s.dur>{lo}),
        costs AS (SELECT w.utid,SUM(MIN(w.ts+w.dur,f.ts+f.dur)-MAX(w.ts,f.ts)) covered_ns,
          SUM((MIN(w.ts+w.dur,f.ts+f.dur)-MAX(w.ts,f.ts))*f.khz) freq_ns_khz
          FROM work w JOIN freq f ON w.cpu=f.cpu AND f.dur>0 AND w.ts<f.ts+f.dur AND f.ts<w.ts+w.dur GROUP BY w.utid),
        total AS (SELECT utid,SUM(dur) cpu_ns,COUNT(*) slices FROM work GROUP BY utid)
        SELECT t.tid,t.name,total.cpu_ns/1e9 cpu_seconds,total.slices,
          costs.covered_ns*1.0/total.cpu_ns clock_coverage,
          costs.freq_ns_khz/costs.covered_ns/1e6 active_ghz,costs.freq_ns_khz/1e6 estimated_cycles
          FROM total JOIN thread t USING(utid) LEFT JOIN costs USING(utid) ORDER BY total.cpu_ns DESC""")
        errors=rows(tp,"SELECT name,value FROM stats WHERE value>0 AND (severity!='info' OR name LIKE '%lost%' OR name LIKE '%overwrit%' OR name LIKE '%discard%')")
        states=rows(tp,f"""SELECT t.tid,t.name,s.state,s.io_wait,s.blocked_function,
          SUM(MIN(s.ts+s.dur,{hi})-MAX(s.ts,{lo}))/1e9 seconds,COUNT(*) intervals
          FROM thread_state s JOIN thread t USING(utid) WHERE t.upid={upid} AND s.dur>0
          AND s.ts<{hi} AND s.ts+s.dur>{lo} GROUP BY s.utid,s.state,s.io_wait,s.blocked_function
          ORDER BY seconds DESC LIMIT 90""")
    result=dict(owner=receipt['owner'],activeThreadClocks=clocks,clockWindow=dict(**bounds,seconds=(hi-lo)/1e9),
                traceErrors=errors,scheduleUsable=not errors,threadStates=states,
                method='Identical clipped CPU-frequency/scheduled-time integration as own-core analyzer',
                note=__doc__.strip())
    with (folder/'analysis-active-window.json').open('x',encoding='utf-8') as stream:json.dump(result,stream,indent=2)
    print(json.dumps(dict(clocks=clocks[:9],traceErrors=errors,window=result['clockWindow']),indent=1))

if __name__=='__main__':main(Path(sys.argv[1]))
