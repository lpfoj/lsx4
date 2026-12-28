"""Bounded same-package diagnosis, separate from accepted FPS windows.

Uses normal Android tracing/profiling permission only. No root, GPU/governor
changes, reinstalls or game writes. The two authorities retain independent pins.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import time
import ps5_reference_deep_control as reference
import sons_primary_parity_control as own

CONFIG = b'''buffers { size_kb: 65536 fill_policy: RING_BUFFER }
duration_ms: 12000
write_into_file: true
file_write_period_ms: 1000
flush_period_ms: 1000
builtin_data_sources { snapshot_interval_ms: 1000 }
data_sources { config { name: "linux.ftrace" ftrace_config {
 ftrace_events: "sched/sched_switch"
 ftrace_events: "sched/sched_waking"
 ftrace_events: "sched/sched_wakeup"
 ftrace_events: "sched/sched_process_exit"
 ftrace_events: "sched/sched_process_free"
 ftrace_events: "task/task_newtask"
 ftrace_events: "task/task_rename"
 ftrace_events: "power/cpu_frequency"
 ftrace_events: "power/cpu_idle"
 compact_sched { enabled: true }
} } }
data_sources { config { name: "linux.process_stats" process_stats_config {
 scan_all_processes_on_start: true
 record_process_age: true
} } }
data_sources { config { name: "linux.sys_stats" sys_stats_config {
 cpufreq_period_ms: 250
} } }
data_sources { config { name: "android.surfaceflinger.frametimeline" } }
'''


def capture(mode, label, frequency=99):
    assert mode in ('own', 'reference') and label.isalnum()
    assert frequency in (99,999)
    authority = own if mode == 'own' else reference
    owner, maps = authority.owned()
    pid, start = str(owner['pid']), owner['start']
    target = reference.ROOT / (mode + '-' + label)
    target.mkdir(exist_ok=False)
    d = authority.D
    core = owner['primaryCore'] if mode == 'own' else owner['referenceCore']
    symbols = (Path(owner['nativeUpdate']['source']) / 'liblsx4_executor_ps5_android.so.linked'
               if mode == 'own' else reference.FIXTURE / reference.CORE_NAME)
    stripped = symbols.with_suffix('') if mode == 'own' else symbols
    with stripped.open('rb') as stream:
        assert hashlib.file_digest(stream, 'sha256').hexdigest() == core
    receipt = dict(mode=mode, owner=owner, core=core, symbols=str(symbols),
                   notFpsAcceptance=True, rootOrGovernorChanges=False,
                   sourceSha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    receipt['cpuSampleFrequencyHz'] = frequency
    (target / 'capture-start.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    (target / 'maps-before.txt').write_text(maps, encoding='utf-8')
    (target / 'before.png').write_bytes(d.call('exec-out', 'screencap', '-p').stdout)
    (target / 'thermal-before.txt').write_bytes(d.call('shell', 'dumpsys', 'thermalservice').stdout)

    def check():
        current = reference.identity() if mode == 'reference' else own.owned()[0]
        assert (str(current['pid']), current['start']) == (pid, start)



    tag = 'lsx4-deep-' + mode + '-' + pid + '-' + start + '-' + label
    public = '/data/local/tmp/' + tag + '.data'
    private = 'files/' + tag + '.data'
    assert d.call('shell', 'test', '-e', public, check=False).returncode == 1
    assert d.app('test', '-e', private, check=False).returncode == 1
    sampled = subprocess.run([*d.base, 'shell', '/system/bin/simpleperf', 'record',
        '--app', 'app.lsx4.android', '-e', 'cpu-clock', '-p', pid,
        '--duration', '8', '-f', str(frequency), '-g', '-o', public], capture_output=True, timeout=55)
    (target / 'record.txt').write_bytes(sampled.stdout + sampled.stderr)
    receipt['recordExit'] = sampled.returncode
    check()
    if sampled.returncode == 0:
        d.app('cp', public, private)
        data = d.call('exec-out', 'run-as', 'app.lsx4.android', 'cat', private).stdout
        assert len(data) > 100 and hashlib.sha256(data).hexdigest() == d.digest(private)
        (target / 'cpu.data').write_bytes(data)
        receipt['profileSha256'] = hashlib.sha256(data).hexdigest()
        (target / 'samples.txt').write_bytes(d.app('/system/bin/simpleperf', 'report-sample',
            '-i', private, '--show-callchain').stdout)
        (target / 'report.txt').write_bytes(d.app('/system/bin/simpleperf', 'report',
            '-i', private, '--sort', 'tid,comm,dso,symbol', '--percent-limit', '0', '-n').stdout)

    receipt['hardwareHostStart'] = time.monotonic()
    stat = subprocess.run([*d.base, 'shell', '/system/bin/simpleperf', 'stat',
        '--app', 'app.lsx4.android', '-p', pid, '--group', 'cpu-cycles,instructions',
        '--duration', '6', '--per-thread', '--csv'], capture_output=True, timeout=30)
    (target / 'hardware-stat.txt').write_bytes(stat.stdout + stat.stderr)
    receipt['hardwareStatExit'] = stat.returncode
    receipt['hardwareHostEnd'] = time.monotonic()
    check()

    remote_trace = '/data/misc/perfetto-traces/' + tag + '.perfetto-trace'
    assert d.call('shell', 'test', '-e', remote_trace, check=False).returncode == 1
    (target / 'config.pbtxt').write_bytes(CONFIG)
    traced = subprocess.run([*d.base, 'shell', 'perfetto', '--txt', '-c', '-', '-o', remote_trace],
                            input=CONFIG, capture_output=True, timeout=35)
    (target / 'trace-record.txt').write_bytes(traced.stdout + traced.stderr)
    receipt['traceExit'] = traced.returncode
    check()
    if traced.returncode == 0:
        pulled = d.call('pull', remote_trace, str(target / 'schedule.perfetto-trace'), check=False)
        (target / 'trace-pull.txt').write_bytes(pulled.stdout + pulled.stderr)
        receipt['tracePullExit'] = pulled.returncode
        if pulled.returncode == 0:
            with (target / 'schedule.perfetto-trace').open('rb') as stream:
                receipt['traceSha256'] = hashlib.file_digest(stream, 'sha256').hexdigest()
    (target / 'after.png').write_bytes(d.call('exec-out', 'screencap', '-p').stdout)
    (target / 'thermal-after.txt').write_bytes(d.call('shell', 'dumpsys', 'thermalservice').stdout)
    (target / 'native-logcat.txt').write_bytes(d.call('logcat', '-d', '--pid', pid, '-T', owner['logStart']).stdout)
    receipt['capturedAt'] = time.time()
    (target / 'receipt.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    print(json.dumps(dict(path=str(target), pid=pid, record=sampled.returncode,
                          hardware=stat.returncode, trace=traced.returncode)), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('own', 'reference'))
    parser.add_argument('label')
    parser.add_argument('--frequency',type=int,choices=(99,999),default=99)
    args = parser.parse_args()
    capture(args.mode, args.label,args.frequency)
