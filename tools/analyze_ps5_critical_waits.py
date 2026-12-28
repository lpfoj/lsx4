"""Offline causal wait summaries for the exact recorded critical threads."""
import hashlib
import json
from pathlib import Path
import sys
from perfetto.trace_processor import TraceProcessor,TraceProcessorConfig
from analyze_ps5_deep_parity import BIN,rows

def main(folder):
    receipt=json.loads((folder/'receipt.json').read_text())
    analysis=json.loads((folder/'analysis-active-window.json').read_text())
    trace=folder/'schedule.perfetto-trace'
    with trace.open('rb') as stream:assert hashlib.file_digest(stream,'sha256').hexdigest()==receipt['traceSha256']
    tids=[r['tid'] for r in analysis['activeThreadClocks'][:6]]
    lo,hi=analysis['clockWindow']['lo'],analysis['clockWindow']['hi']
    tids_sql=','.join(map(str,tids))
    with TraceProcessor(trace=str(trace),config=TraceProcessorConfig(bin_path=str(BIN),load_timeout=30)) as tp:
        fields=rows(tp,'PRAGMA table_info(thread_state)')
        assert 'waker_utid' in [r['name'] for r in fields]
        states=rows(tp,f'''SELECT t.tid,t.name,s.state,s.io_wait,s.blocked_function,
          SUM(MIN(s.ts+s.dur,{hi})-MAX(s.ts,{lo}))/1e9 seconds,COUNT(*) intervals
          FROM thread_state s JOIN thread t USING(utid)
          WHERE t.tid IN ({tids_sql}) AND t.upid=(SELECT upid FROM process WHERE pid={receipt['owner']['pid']})
          AND s.dur>0 AND s.ts<{hi} AND s.ts+s.dur>{lo}
          GROUP BY s.utid,s.state,s.io_wait,s.blocked_function ORDER BY t.tid,seconds DESC''')
        wakers=rows(tp,f'''SELECT t.tid,t.name,s.state,w.tid waker_tid,w.name waker_name,
          SUM(MIN(s.ts+s.dur,{hi})-MAX(s.ts,{lo}))/1e9 seconds,COUNT(*) intervals
          FROM thread_state s JOIN thread t USING(utid) LEFT JOIN thread w ON w.utid=s.waker_utid
          WHERE t.tid IN ({tids_sql}) AND t.upid=(SELECT upid FROM process WHERE pid={receipt['owner']['pid']})
          AND s.dur>0 AND s.ts<{hi} AND s.ts+s.dur>{lo} AND s.state NOT IN ('Running','R','R+')
          GROUP BY s.utid,s.state,s.waker_utid ORDER BY t.tid,seconds DESC''')
    result=dict(ownerPid=receipt['owner']['pid'],traceSha256=receipt['traceSha256'],
        clockWindow=analysis['clockWindow'],traceErrors=analysis['traceErrors'],states=states,wakers=wakers,
        note='Observed sleeping intervals and recorded waker identity, not stack attribution or proof of a specific Vulkan wait.')
    with (folder/'critical-waits.json').open('x') as stream:json.dump(result,stream,indent=2)
    print(json.dumps(result,indent=2))
if __name__=='__main__':main(Path(sys.argv[1]))
