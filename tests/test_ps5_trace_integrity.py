import copy,unittest
from tools.audit_ps5_trace_integrity import compare,describe,pb,streamed

class TraceIntegrity(unittest.TestCase):
    def fixture(self,start):
        t=pb.Trace();s=t.packet.add().trace_stats
        s.chunks_discarded=17;s.producers_seen=204
        s.buffer_stats.add().chunks_written=10
        s.final_flush_outcome=pb.TraceStats.FINAL_FLUSH_SUCCEEDED
        p=t.packet.add().process_tree.processes.add();p.pid=2456;p.cmdline.append('/system/bin/traced')
        for phase,now in ((pb.FtraceStats.START_OF_TRACE,start),(pb.FtraceStats.END_OF_TRACE,start+12)):
            f=t.packet.add().ftrace_stats;f.phase=phase
            for cpu in range(8):c=f.cpu_stats.add();c.cpu=cpu;c.now_ts=now
        return t
    def test_only_proven_same_service_baseline_can_classify_count_as_old(self):
        baseline=describe(self.fixture(100));current=describe(self.fixture(200))
        self.assertTrue(compare(current,baseline)['currentSessionLossFree'])
        for name,value in (('daemonPid',2457),('globalDiscarded',18),('producersSeen',203),
                ('start',111),('globalPatchesDiscarded',1),('invalidPackets',1),('flushesFailed',1),
                ('finalFlushSucceeded',False),('latePacketLossSequences',[2])):
            bad=copy.deepcopy(current);bad[name]=value
            self.assertFalse(compare(bad,baseline)['currentSessionLossFree'],name)
        for field in current['buffers'][0]:
            bad=copy.deepcopy(current);bad['buffers'][0][field]=1
            self.assertFalse(compare(bad,baseline)['currentSessionLossFree'],field)
        for field in current['ftraceLossDeltas'][0]:
            bad=copy.deepcopy(current);bad['ftraceLossDeltas'][0][field]=1
            self.assertFalse(compare(bad,baseline)['currentSessionLossFree'],field)
    def test_packet_loss_is_not_silently_dismissed_as_start_marker(self):
        t=self.fixture(200)
        p=t.packet.add();p.trusted_packet_sequence_id=2;p.previous_packet_dropped=True
        self.assertFalse(describe(t)['latePacketLossSequences'])
        p=t.packet.add();p.trusted_packet_sequence_id=2;p.previous_packet_dropped=True
        self.assertEqual(describe(t)['latePacketLossSequences'],[2])
    def test_streamed_proof_requires_multiple_unchanged_snapshots_and_all_local_checks(self):
        current=describe(self.fixture(100))
        current['statsSnapshots']=[dict(bootTimestampNanoseconds=(100+i)*10**9,
            globalDiscarded=17,globalPatchesDiscarded=0) for i in range(6)]
        proof=streamed(current)
        self.assertTrue(proof['observedWindowLossFree'])
        self.assertEqual(proof['usableClockBoundsNanoseconds'],[101*10**9,104*10**9])
        bad=copy.deepcopy(current);bad['statsSnapshots'][3]['globalDiscarded']=18
        self.assertFalse(streamed(bad)['observedWindowLossFree'])
        bad=copy.deepcopy(current);bad['buffers'][0]['trace_writer_packet_loss']=1
        self.assertFalse(streamed(bad)['observedWindowLossFree'])
        bad=copy.deepcopy(current);bad['statsSnapshots']=bad['statsSnapshots'][:3]
        self.assertFalse(streamed(bad)['observedWindowLossFree'])
    def test_unspecified_streaming_stats_need_real_final_flush_events(self):
        t=self.fixture(200);t.packet[0].trace_stats.final_flush_outcome=pb.TraceStats.FINAL_FLUSH_UNSPECIFIED
        self.assertFalse(describe(t)['finalFlushSucceeded'])
        for name in ('flush_started','all_data_sources_flushed','tracing_disabled','read_tracing_buffers_completed'):
            setattr(t.packet.add().service_event,name,True)
        self.assertTrue(describe(t)['serviceFinalFlushProven'])
        self.assertTrue(describe(t)['finalFlushSucceeded'])
        t.packet[0].trace_stats.final_flush_outcome=pb.TraceStats.FINAL_FLUSH_FAILED
        self.assertFalse(describe(t)['finalFlushSucceeded'])
if __name__=='__main__':unittest.main()
