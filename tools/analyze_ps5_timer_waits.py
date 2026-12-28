"""Offline sleep-to-runnable attribution, not proof of an HLE wait's cause."""
import hashlib
import json
from pathlib import Path
import sys
from perfetto.trace_processor import TraceProcessor, TraceProcessorConfig
from analyze_ps5_deep_parity import BIN, rows


def main(folder):
    receipt = json.loads((folder/'receipt.json').read_text())
    trace = folder/'schedule.perfetto-trace'
    with trace.open('rb') as stream:
        assert hashlib.file_digest(stream, 'sha256').hexdigest() == receipt['traceSha256']
    with TraceProcessor(trace=str(trace), config=TraceProcessorConfig(bin_path=str(BIN), load_timeout=30)) as tp:
        process = rows(tp, f"SELECT upid FROM process WHERE pid={int(receipt['owner']['pid'])}")
        assert len(process) == 1
        upid = int(process[0]['upid'])
        bounds = rows(tp, 'SELECT start_ts AS lo,end_ts AS hi FROM trace_bounds')[0]
        lo, hi = int(bounds['lo']), int(bounds['hi'])
        proof = folder/'integrity-streamed-window-v2.json'
        if proof.exists():
            integrity = json.loads(proof.read_text())
            assert integrity['observedWindowLossFree'] and all(integrity['checks'].values())
            assert integrity['currentTraceSha256'] == receipt['traceSha256']
            lo, hi = integrity['usableClockBoundsNanoseconds']
        sql = f'''WITH wake AS (
          SELECT s.*,LEAD(s.ts) OVER(PARTITION BY s.utid ORDER BY s.ts) next_ts,
            LEAD(s.state) OVER(PARTITION BY s.utid ORDER BY s.ts) next_state,
            LEAD(s.waker_utid) OVER(PARTITION BY s.utid ORDER BY s.ts) next_waker,
            LEAD(s.irq_context) OVER(PARTITION BY s.utid ORDER BY s.ts) next_irq
          FROM thread_state s JOIN thread t USING(utid) WHERE t.upid={upid})
          SELECT t.tid,t.name,w.tid waker_tid,w.name waker_context,s.next_irq irq_context,
            CAST(s.dur/1000000 AS INT) sleep_ms_floor,COUNT(*) intervals,
            SUM(s.dur)/1e9 seconds,MIN(s.dur)/1e6 min_ms,MAX(s.dur)/1e6 max_ms
          FROM wake s JOIN thread t USING(utid) LEFT JOIN thread w ON w.utid=s.next_waker
          WHERE s.state='S' AND s.next_state='R' AND s.next_ts=s.ts+s.dur
            AND s.dur>0 AND s.ts>={lo} AND s.ts+s.dur<={hi}
          GROUP BY s.utid,s.next_waker,s.next_irq,sleep_ms_floor ORDER BY seconds DESC'''
        waits = rows(tp, sql)
        errors = rows(tp, "SELECT name,value FROM stats WHERE value>0 AND (severity!='info' OR name LIKE '%lost%' OR name LIKE '%overwrit%' OR name LIKE '%discard%')")
    result = dict(owner=receipt['owner'], bounds=[lo, hi], seconds=(hi-lo)/1e9,
                  waits=waits, rawTraceErrors=errors, irqTaskNameIsContextNotCause=True,
                  notFpsAcceptance=True, waitCallsiteUnknown=True)
    with (folder/'timer-waits-v2.json').open('x') as stream:
        json.dump(result, stream, indent=2)
    print(json.dumps(waits[:24], indent=1), flush=True)


if __name__ == '__main__':
    main(Path(sys.argv[1]))
