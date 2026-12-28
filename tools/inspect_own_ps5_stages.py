"""Read bounded CPU/wall counters, never touch process memory or protections.

The real Android compiler emits offsetof/sizeof from the EXACT frozen headers.
This compile-only descriptor is not linked/loaded into an app. Native stage
timing is diagnostic overhead, NOT an FPS benchmark or GPU execution timer.
"""
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import time
import sons_primary_parity_control as p

BIN = Path(r'C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin')
FIELDS = ('admitted closed completed open late invalid_clock wrong_thread abandoned '
          'wall_ns thread_cpu_ns max_wall_ns max_thread_cpu_ns').split()


def main(label, output_root=None):
    assert label.isalnum()
    owner, maps = p.owned()
    candidate = Path(owner['nativeUpdate']['source'])
    receipt = json.loads((candidate / 'verification.json').read_text())
    linked = candidate / 'liblsx4_executor_ps5_android.so.linked'
    raw = linked.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == receipt['linkedSha256']
    inputs = json.loads((candidate / 'source-inputs-after.json').read_text())
    repo = Path(__file__).resolve().parents[1]
    headers = ('src/executor/ps5_desktop/ps5_stage_accounting_runtime.h',
               'src/executor/ps5_desktop/ps5_bounded_stage_accounting.h')
    for name in headers:
        assert hashlib.sha256((repo/name).read_bytes()).hexdigest() == inputs[name]
    output = (p.ROOT if output_root is None else Path(output_root)) / ('stages-' + label)
    output.mkdir(exist_ok=False)
    probe = Path(__file__).with_name('ps5_stage_counter_layout.cpp')
    assembly = output / 'android-layout.s'
    subprocess.run([str(BIN/'clang++.exe'), '--target=aarch64-linux-android28',
                    '--sysroot='+str(BIN.parent/'sysroot'), '-std=c++20', '-O2', '-fno-access-control',
                    '-DLSX4_PS5_DESKTOP_PATH=1', '-S', str(probe), '-o', str(assembly)],
                   check=True, capture_output=True, timeout=60)
    text = assembly.read_text()
    body = text.split('lsx4_stage_counter_layout:', 1)[1].split('.size', 1)[0]
    layout = [int(v) for v in re.findall(r'\.xword\s+(\d+)', body)]
    assert len(layout) == 33 and 0 < layout[0] <= 4096 and layout[3] == 0
    key_header = (repo/headers[1]).read_text()
    enum = key_header.split('enum class Ps5StageKey : std::uint32_t {', 1)[1].split('};', 1)[0]
    enum = re.sub(r'//[^\n]*', '', enum)
    names = [v.strip() for v in enum.split(',') if v.strip() and v.strip() != 'Count']
    assert len(names) == layout[2] and layout[20] == 12*8
    assert layout[19] + layout[2]*layout[20] <= layout[1]
    symbols = subprocess.check_output([str(BIN/'llvm-nm.exe'), '-an', str(linked)], text=True)
    symbol = re.findall(r'^([0-9a-f]+) [bBdD] g_ps5_stage_accounting$', symbols, re.M)
    assert len(symbol) == 1
    assert raw[:6] == b'\x7fELF\x02\x01' and struct.unpack_from('<H', raw, 16)[0] == 3
    phoff = struct.unpack_from('<Q', raw, 32)[0]
    phsize, count = struct.unpack_from('<HH', raw, 54)
    loads = [struct.unpack_from('<IIQQQQQQ', raw, phoff+i*phsize)
             for i in range(count) if struct.unpack_from('<I', raw, phoff+i*phsize)[0] == 1]
    assert loads and min(row[2] for row in loads) == min(row[3] for row in loads) == 0
    rows = [row.split() for row in maps.splitlines()
            if p.RUNTIME in row and row.split()[4] == owner['inode']]
    origins = [int(row[0].split('-')[0], 16) for row in rows if int(row[2], 16) == 0]
    assert len(origins) == 1
    address = origins[0] + int(symbol[0], 16)
    size = layout[0]
    assert any(int(row[0].split('-')[0], 16) <= address and
               address+size <= int(row[0].split('-')[1], 16) and row[1][0] == 'r' for row in rows)
    def read():
        result = p.D.call('exec-out', 'run-as', 'app.lsx4.android', 'dd',
                          'if=/proc/'+str(owner['pid'])+'/mem', 'bs=1',
                          'skip='+str(address), 'count='+str(size), 'status=none', check=False)
        assert result.returncode == 0 and len(result.stdout) == size, 'Read refused; no security fallback'
        return result.stdout
    first = read(); time.sleep(.2); second = read()
    (output/'counters-first.bin').write_bytes(first)
    (output/'counters-second.bin').write_bytes(second)
    u64 = lambda offset: struct.unpack_from('<Q', second, offset)[0]
    phase, reason = (struct.unpack_from('<I', second, at)[0] for at in layout[9:11])
    gate = u64(layout[14])
    settled = phase == 3 and bool(gate >> 63) and (gate & ((1 << 63)-1)) == 0
    record = dict(owner=owner, method='same-uid-read-only-no-pause-no-injection',
                  frozenHeaders={name: inputs[name] for name in headers},
                  layoutProbeSha256=hashlib.sha256(probe.read_bytes()).hexdigest(),
                  compilerTarget='aarch64-linux-android28', layout=layout,
                  receivedBytes=size, stableBytes=first == second, settled=settled,
                  phase=phase, reason=reason, eligibility=second[layout[4]],
                  armed=second[layout[5]], stampReads=u64(layout[6]),
                  stampFailures=u64(layout[7]), armFailures=u64(layout[8]),
                  startNs=u64(layout[11]), deadlineNs=u64(layout[12]),
                  closedNs=u64(layout[13]), openOrReserving=gate & ((1 << 63)-1),
                  admissions=u64(layout[15]), invalidStarts=u64(layout[16]),
                  invalidParents=u64(layout[17]), capacityRefusals=u64(layout[18]),
                  timingNote='Inclusive nested CPU/wall costs, never sum parents and children; NOT FPS/GPU time', stages=[])
    for index, name in enumerate(names):
        offset = layout[19] + index*layout[20]
        values = {field: u64(offset+at) for field, at in zip(FIELDS, layout[21:])}
        record['stages'].append(dict(name=name, **values))
    current, _ = p.owned()
    assert (current['pid'], current['start']) == (owner['pid'], owner['start'])
    record['accepted'] = bool(settled and first == second and reason == 1 and
                              not any(record[key] for key in ('stampFailures', 'armFailures', 'invalidStarts',
                                                             'invalidParents', 'capacityRefusals')) and
                              not any(stage[key] for stage in record['stages']
                                      for key in ('open', 'invalid_clock', 'wrong_thread', 'abandoned')))
    (output/'record.json').write_text(json.dumps(record, indent=2), encoding='utf-8')
    print(json.dumps(dict(path=str(output), accepted=record['accepted'], settled=settled,
                         stable=record['stableBytes'], admissions=record['admissions'])), flush=True)
    if record['accepted']:
        for stage in sorted(record['stages'], key=lambda row: row['wall_ns'], reverse=True)[:12]:
            print(stage['name'], 'calls', stage['completed'], 'wall-ms', round(stage['wall_ns']/1e6, 3),
                  'thread-cpu-ms', round(stage['thread_cpu_ns']/1e6, 3), flush=True)


if __name__ == '__main__':
    main(sys.argv[1])
