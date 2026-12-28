"""Exact-owned R80 diagnostic only: sampled NIDs and native allocation stacks.

Uses supported simpleperf/Perfetto and ordinary same-UID read-only proc access.
No ptrace, custom injection, security/property change, guest write or FPS acceptance.
"""
import collections
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import time
import sons_primary_parity_control as p
from ps5_raw_perf_samples import samples

BIN = Path(r'C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin')


def capture(label):
    assert label.isalnum()
    owner, maps = p.owned()
    assert owner['primaryCore'] == 'c03bfa76d7aa221a080e0986ea8cf5b9ca06bcf26c1b010b6f4382451b4d680a'
    candidate = Path(owner['nativeUpdate']['source'])
    linked = candidate / 'liblsx4_executor_ps5_android.so.linked'
    assert hashlib.sha256(linked.read_bytes()).hexdigest() == 'bc11f8638ced94db18760644352b2dea4c9d196435b85008d6ec31695e2df9f3'
    root = Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030') / ('hot-' + label)
    root.mkdir(exist_ok=False)
    pid = str(owner['pid'])
    rows = [line.split() for line in maps.splitlines()]
    origins = [int(r[0].split('-')[0], 16) for r in rows
               if p.RUNTIME in r[-1] and r[4] == owner['inode'] and int(r[2], 16) == 0]
    assert len(origins) == 1
    base = origins[0]
    def check():
        current, _ = p.owned()
        assert (current['pid'], current['start']) == (owner['pid'], owner['start'])
    def read(address, count):
        assert 0 < count <= 16
        assert any(r[1].startswith('r') and int(r[0].split('-')[0], 16) <= address and
                   address+count <= int(r[0].split('-')[1], 16) for r in rows)
        result = p.D.call('exec-out', 'run-as', 'app.lsx4.android', 'dd',
            'if=/proc/'+pid+'/mem', 'bs=1', 'skip='+str(address), 'count='+str(count),
            'status=none', check=False)
        assert result.returncode == 0 and len(result.stdout) == count, result.stderr.decode(errors='replace')
        return result.stdout
    nm = subprocess.check_output([str(BIN/'llvm-nm.exe'), '-anC', str(linked)], text=True)
    generation, = re.findall(r'^([0-9a-f]+) [bBdD] \(anonymous namespace\)::g_hle_binding_generation$', nm, re.M)
    generation_address = base+int(generation, 16)
    before_generation = read(generation_address, 8)
    receipt = dict(owner=owner, sourceSha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        notFpsAcceptance=True, noRoot=True, noSecurityChanges=True, noCustomInjection=True,
        generationBefore=before_generation.hex(), exactR80StackSlot=0x1c0,
        stackSlotProof='Pinned R80 disassembly stores returned HleSymbol string_view at SP+0x1c0/0x1c8 after PC80853c')
    (root/'maps.txt').write_text(maps)
    guard = subprocess.Popen([*p.D.base, 'shell', 'input', 'swipe', '185', '205', '185', '205', '90000'],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    began = time.monotonic()
    try:
        (root/'before.png').write_bytes(p.D.call('exec-out', 'screencap', '-p').stdout)
        p.begin_input_watch()
        time.sleep(3)
        public = '/data/local/tmp/lsx4-hot-'+pid+'-'+label+'.data'
        private = 'files/lsx4-hot-'+pid+'-'+label+'.data'
        assert p.D.call('shell', 'test', '-e', public, check=False).returncode == 1
        assert p.D.app('test', '-e', private, check=False).returncode == 1
        record = subprocess.run([*p.D.base, 'shell', '/system/bin/simpleperf', 'record',
            '--app', 'app.lsx4.android', '-p', pid, '-e', 'cpu-clock', '--duration', '8', '-f', '99',
            '--call-graph', 'dwarf,1024', '--no-unwind', '--no-callchain-joiner', '--no-cut-samples',
            '-o', public], capture_output=True, timeout=40)
        (root/'raw-record.txt').write_bytes(record.stdout+record.stderr)
        receipt['rawRecordExit'] = record.returncode
        check()
        if record.returncode == 0:
            p.D.app('cp', public, private)
            data = p.D.call('exec-out', 'run-as', 'app.lsx4.android', 'cat', private).stdout
            assert hashlib.sha256(data).hexdigest() == p.D.digest(private)
            (root/'raw-cpu.data').write_bytes(data)
            receipt['rawSha256'] = hashlib.sha256(data).hexdigest()
            parsed = list(samples(data))
            selected = [r for r in parsed if r['pid'] == int(pid) and
                        0x80853c <= r['ip']-base < 0x815d1c and len(r['stack']) >= 0x1d0]
            pointers = collections.Counter()
            observed = []
            for r in selected:
                pointer, length = struct.unpack_from('<QQ', r['stack'], 0x1c0)
                if length == 11:
                    pointers[pointer] += 1
                    observed.append(dict(tid=r['tid'], pc=hex(r['ip']-base), pointer=hex(pointer)))
            assert len(pointers) <= 128
            after_generation = read(generation_address, 8)
            receipt['generationAfter'] = after_generation.hex()
            assert before_generation == after_generation, 'Binding generation changed; do not attribute old pointers'
            names = {}
            for pointer in pointers:
                raw = read(pointer, 12)
                if re.fullmatch(rb'[A-Za-z0-9+\-]{11}\x00', raw):
                    names[pointer] = raw[:11].decode()
            counts = collections.Counter()
            for row in observed:
                if int(row['pointer'], 16) in names:
                    row['nid'] = names[int(row['pointer'], 16)]
                    counts[(row['tid'], row['nid'])] += 1
            report = dict(totalSamples=len(parsed), hleSamples=len(selected),
                qualifiedSamples=sum(counts.values()), counts=[dict(tid=t, nid=n, samples=c)
                for (t, n), c in counts.most_common()], observations=observed,
                note='Sampled CPU attribution, not call frequency or full-HLE cost; unqualified/stale stack slots omitted.')
            (root/'hot-nids.json').write_text(json.dumps(report, indent=2))
            print(json.dumps({k:v for k,v in report.items() if k != 'observations'}), flush=True)
        config = ('''buffers { size_kb: 16384 fill_policy: RING_BUFFER }
duration_ms: 10000
data_sources { config { name: "android.heapprofd" heapprofd_config {
 pid: '''+pid+'''
 sampling_interval_bytes: 4096
 shmem_size_bytes: 8388608
 block_client: false
 no_startup: true
 continuous_dump_config { dump_phase_ms: 4000 dump_interval_ms: 4000 }
} } }
''').encode()
        remote = '/data/misc/perfetto-traces/lsx4-heap-'+pid+'-'+label+'.perfetto-trace'
        assert p.D.call('shell', 'test', '-e', remote, check=False).returncode == 1
        (root/'heap-config.pbtxt').write_bytes(config)
        traced = subprocess.run([*p.D.base, 'shell', 'perfetto', '--txt', '-c', '-', '-o', remote],
            input=config, capture_output=True, timeout=35)
        (root/'heap-record.txt').write_bytes(traced.stdout+traced.stderr)
        receipt['heapRecordExit'] = traced.returncode
        check()
        if traced.returncode == 0:
            pulled = p.D.call('pull', remote, str(root/'heap.perfetto-trace'), check=False)
            (root/'heap-pull.txt').write_bytes(pulled.stdout+pulled.stderr)
            receipt['heapPullExit'] = pulled.returncode
        (root/'after.png').write_bytes(p.D.call('exec-out', 'screencap', '-p').stdout)
        print('Separate allocation capture finished; verify actual heap samples before claiming attribution', flush=True)
    finally:
        guard.wait(timeout=max(1, 100-(time.monotonic()-began)))
        receipt['guardReleased'] = guard.returncode == 0
        (root/'receipt.json').write_text(json.dumps(receipt, indent=2))
        p.close()
        p.restore()


if __name__ == '__main__':
    raise SystemExit('Disabled: Android simpleperf_app_runner refused --no-unwind. Do not bypass its allowlist. Use existing in-app HLE counters and supported heap tracing instead.')
