"""Distinguish per-session loss from an unchanged tracing-service lifetime count.

Original analysis is never overwritten. Source for service-wide counters:
https://chromium.googlesource.com/external/github.com/google/perfetto/+/7b5381407c454b71f77bf83bcdfc93f1da69b63b/src/tracing/service/tracing_service_impl.cc
CopyProducerPageIntoLogBuffer updates service chunks_discarded_; GetTraceStats
exports that same service member, while buffer stats and flushes are session-local.
Require an earlier, same-daemon trace proving the baseline count, not a waiver.
"""
import hashlib,json,sys
from pathlib import Path
from perfetto.protos.perfetto.trace import perfetto_trace_pb2 as pb

def describe(trace):
    stats=[p.trace_stats for p in trace.packet if p.HasField('trace_stats')]
    assert stats
    s=stats[-1]
    daemons={p.pid for packet in trace.packet if packet.HasField('process_tree')
        for p in packet.process_tree.processes if '/system/bin/traced' in p.cmdline}
    assert len(daemons)==1
    phases={}
    for p in trace.packet:
        if not p.HasField('ftrace_stats'):continue
        f=p.ftrace_stats
        phases[f.phase]={c.cpu:dict(now=c.now_ts,overrun=c.overrun,
            commit_overrun=c.commit_overrun,dropped_events=c.dropped_events) for c in f.cpu_stats}
    assert set(phases)=={pb.FtraceStats.START_OF_TRACE,pb.FtraceStats.END_OF_TRACE}
    start,end=phases[pb.FtraceStats.START_OF_TRACE],phases[pb.FtraceStats.END_OF_TRACE]
    assert set(start)==set(end) and start
    losses={cpu:{key:end[cpu][key]-start[cpu][key]
        for key in ('overrun','commit_overrun','dropped_events')} for cpu in start}
    buffer_keys=('chunks_overwritten','chunks_discarded','trace_writer_packet_loss','patches_failed','abi_violations')
    buffers=[{key:getattr(b,key) for key in buffer_keys} for snapshot in stats for b in snapshot.buffer_stats]
    snapshots=[];clock=None
    for p in trace.packet:
        if p.HasField('clock_snapshot'):
            clock=next((c.timestamp for c in p.clock_snapshot.clocks if c.clock_id==6),clock)
        if p.HasField('trace_stats'):
            snapshots.append(dict(bootTimestampNanoseconds=clock,globalDiscarded=p.trace_stats.chunks_discarded,
                globalPatchesDiscarded=p.trace_stats.patches_discarded))
    sequences=set();late_packet_loss=[]
    for p in trace.packet:
        seq=p.trusted_packet_sequence_id
        if p.previous_packet_dropped and seq in sequences:late_packet_loss.append(seq)
        sequences.add(seq)
    started=[i for i,p in enumerate(trace.packet) if p.HasField('service_event') and p.service_event.flush_started]
    flushed=[i for i,p in enumerate(trace.packet) if p.HasField('service_event') and p.service_event.all_data_sources_flushed]
    disabled=[i for i,p in enumerate(trace.packet) if p.HasField('service_event') and p.service_event.tracing_disabled]
    read_done=[i for i,p in enumerate(trace.packet) if p.HasField('service_event') and p.service_event.read_tracing_buffers_completed]
    service_final_flush=bool(started and flushed and disabled and read_done and
        started[-1]<flushed[-1]<=disabled[-1]<read_done[-1])



    final_success=s.final_flush_outcome==pb.TraceStats.FINAL_FLUSH_SUCCEEDED or (
        s.final_flush_outcome==pb.TraceStats.FINAL_FLUSH_UNSPECIFIED and service_final_flush)
    return dict(daemonPid=next(iter(daemons)),globalDiscarded=s.chunks_discarded,
        globalPatchesDiscarded=s.patches_discarded,producersSeen=s.producers_seen,
        start=min(c['now'] for c in start.values()),end=max(c['now'] for c in end.values()),
        ftraceLossDeltas=losses,buffers=buffers,latePacketLossSequences=late_packet_loss,
        statsSnapshots=snapshots,
        invalidPackets=max(v.invalid_packets for v in stats),flushesFailed=max(v.flushes_failed for v in stats),
        finalFlushOutcome=s.final_flush_outcome,serviceFinalFlushProven=service_final_flush,
        finalFlushSucceeded=final_success)

def local_checks(current):
    return dict(
        noKernelLoss=all(v==0 for c in current['ftraceLossDeltas'].values() for v in c.values()),
        noSessionBufferLoss=bool(current['buffers']) and all(v==0 for b in current['buffers'] for v in b.values()),
        noLatePacketLoss=not current['latePacketLossSequences'],
        validPackets=current['invalidPackets']==0,
        flushSucceeded=current['flushesFailed']==0 and current['finalFlushSucceeded'])

def compare(current,baseline):
    checks=dict(**local_checks(current),sameDaemon=current['daemonPid']==baseline['daemonPid'],
        later=current['start']>baseline['end'],
        producersMonotone=current['producersSeen']>=baseline['producersSeen'],
        unchangedServiceDiscards=current['globalDiscarded']==baseline['globalDiscarded'],
        unchangedServicePatchDiscards=current['globalPatchesDiscarded']==baseline['globalPatchesDiscarded'])
    return dict(checks=checks,currentSessionLossFree=all(checks.values()),
        explanation='Unchanged global count is pre-existing in this same service lifetime; session-local loss checks remain mandatory',
        performanceOrClockParityClaim=False)

def streamed(current):
    snapshots=current['statsSnapshots']
    clocks=[v['bootTimestampNanoseconds'] for v in snapshots]
    checks=dict(**local_checks(current),multipleServiceSnapshots=len(snapshots)>=4,
        monotoneSnapshotClocks=bool(clocks) and all(isinstance(v,int) and v>0 for v in clocks) and
            all(a<b for a,b in zip(clocks,clocks[1:])),
        unchangedServiceDiscards=len({v['globalDiscarded'] for v in snapshots})==1,
        unchangedServicePatchDiscards=len({v['globalPatchesDiscarded'] for v in snapshots})==1)
    accepted=all(checks.values())
    return dict(checks=checks,observedWindowLossFree=accepted,
        usableClockBoundsNanoseconds=[clocks[1],clocks[-2]] if accepted else None,
        explanation='All local loss checks pass and service counters are unchanged inside this recording; exclude first and last snapshot intervals',
        performanceOrClockParityClaim=False)

def load(folder):
    receipt=json.loads((folder/'receipt.json').read_text())
    raw=(folder/'schedule.perfetto-trace').read_bytes()
    assert hashlib.sha256(raw).hexdigest()==receipt['traceSha256']
    trace=pb.Trace();trace.ParseFromString(raw)
    return describe(trace),receipt['traceSha256']

def main(folder,baseline_folder):
    if str(baseline_folder)=='--streamed':
        current,current_sha=load(folder)
        result=dict(**streamed(current),current=current,currentTraceSha256=current_sha)
        out=folder/'integrity-streamed-window-v2.json'
        with out.open('x') as stream:json.dump(result,stream,indent=2)
        print(json.dumps(dict(path=str(out),checks=result['checks'],observedWindowLossFree=result['observedWindowLossFree'],
            usableClockBoundsNanoseconds=result['usableClockBoundsNanoseconds'])))
        return
    current,current_sha=load(folder);baseline,baseline_sha=load(baseline_folder)
    result=dict(**compare(current,baseline),current=current,baseline=baseline,
        currentTraceSha256=current_sha,baselineTraceSha256=baseline_sha,baselineFolder=str(baseline_folder))
    out=folder/('integrity-against-'+baseline_folder.name+'.json')
    with out.open('x') as stream:json.dump(result,stream,indent=2)
    print(json.dumps(dict(path=str(out),checks=result['checks'],currentSessionLossFree=result['currentSessionLossFree'])))
if __name__=='__main__':main(Path(sys.argv[1]),Path(sys.argv[2]))
