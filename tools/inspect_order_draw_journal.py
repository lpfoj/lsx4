"""Passive, bounded journal reads for the exact BB2 native; never attach/stop/write.

The entries are CPU command metadata, NOT GPU execution or an atomic frame.
Offsets/entry layout were independently checked against this ELF's nm/DWARF.
The reader does not enable the journal or create a capture arm.
"""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import time

NATIVE = '0a8e59c2aa2f4e54bc86c928ce8610c6d6409aa17fb0b8bdb7c1c74d3db60573'
BUILD_ID = 'da4335a684a06a3513227d0592a2b275943eae23'
PKG = 'app.lsx4.android'
SDK = Path(r'C:\Users\Litesav\AppData\Local\Android\Sdk')
OFFSETS = dict(journal=0x804a098, sequence=0x8412a90, persistent=0x84129d4,
               fast_path_storage=0x3f40084)
ENTRY = 176
CAPACITY = 1024



Q_FIELDS = ('sequence', 'stream', 'tick', 'pipeline', 'handle', 'vs', 'ps', 'cs',
            'address0', 'address1', 'color', 'depth', 'attachment')
Q_OFFSETS = (0, 16, 24, 32, 40, 48, 56, 64, 72, 80, 88, 96, 104)
I_FIELDS = ('variant', 'primitive', 'elements', 'instances', 'max_draw_count',
            'stride', 'width', 'height', 'color_format', 'depth_format', 'colors',
            'descriptor_writes', 'buffer_descriptors', 'image_descriptors')


def decode(first, second):
    assert len(first) == len(second) == ENTRY * CAPACITY
    found = []
    for slot in range(CAPACITY):
        a = first[slot*ENTRY:(slot+1)*ENTRY]
        b = second[slot*ENTRY:(slot+1)*ENTRY]
        sequence = struct.unpack_from('<Q', a)[0]
        if not sequence or a != b or (sequence-1) % CAPACITY != slot:
            continue
        row = {name: struct.unpack_from('<Q', a, off)[0]
               for name, off in zip(Q_FIELDS, Q_OFFSETS)}
        row['op'] = struct.unpack_from('<I', a, 8)[0]
        row.update(zip(I_FIELDS, struct.unpack_from('<14I', a, 112)))
        row['result'] = struct.unpack_from('<i', a, 168)[0]
        if 1 <= row['op'] <= 5:
            found.append(row)
    return sorted(found, key=lambda row: row['sequence'])


def self_test():
    a = bytearray(ENTRY*CAPACITY)
    struct.pack_into('<Q', a, 0, 1)
    struct.pack_into('<I', a, 8, 1)
    struct.pack_into('<Q', a, 56, 0x96b4876f)
    assert len(decode(a, a)) == 1 and decode(a, a)[0]['ps'] == 0x96b4876f
    b = bytearray(a)
    struct.pack_into('<Q', b, 56, 123)
    assert not decode(a, b), 'Changed entry must not become evidence'
    struct.pack_into('<Q', a, 0, 2)
    assert not decode(a, a), 'Wrong ring slot must be rejected'
    struct.pack_into('<Q', a, 0, 0)
    assert not decode(a, a), 'In-flight entry must be rejected'
    print('journal decoder self-test PASS')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run', type=Path)
    p.add_argument('--candidate', type=Path)
    p.add_argument('--out', type=Path)
    p.add_argument('--self-test', action='store_true')
    a = p.parse_args()
    if a.self_test:
        self_test()
        return
    assert a.run and a.candidate and a.out and not a.out.exists()
    owner = json.loads((a.run/'identity.json').read_text())
    assert (owner['pid'], owner['start'], owner['title'], owner['serial']) == (
        4086, '3424674', 'CUSA00785', '10AG263F1B001HM')
    deployment = json.loads((a.candidate/'native-deployment.json').read_text())
    assert deployment['status'] == 'loaded-verified-not-gameplay-acceptance'
    assert deployment['sha256'] == NATIVE
    native = a.candidate/'liblsx4_executor_android.so'
    assert hashlib.sha256(native.read_bytes()).hexdigest() == NATIVE
    llvm = SDK/'ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin'
    for file in (native, native.with_name(native.name+'.symbols')):
        notes = subprocess.check_output([str(llvm/'llvm-readelf.exe'), '-n', str(file)], timeout=20)
        assert re.findall(rb'Build ID: ([0-9a-f]+)', notes) == [BUILD_ID.encode()]
    adb = [str(SDK/'platform-tools/adb.exe'), '-s', owner['serial']]

    def call(*args):
        return subprocess.check_output(adb+list(args), timeout=15)

    def owned(*args):
        return call('exec-out', 'run-as', PKG, *args)

    def identity():
        assert call('shell', 'getprop', 'ro.serialno').strip() == owner['serial'].encode()
        assert call('shell', 'pidof', PKG+':game').strip() == b'4086'
        stat = owned('cat', '/proc/4086/stat').decode()
        fields = stat[stat.rindex(') ')+2:].split()
        assert fields[19] == owner['start'] and fields[0] not in ('T', 't', 'Z')
        assert owned('cat', '/proc/4086/cmdline').split(b'\0')[0] == (PKG+':game').encode()
        assert re.search(rb'TracerPid:\s+0\n', owned('cat', '/proc/4086/status'))

    identity()
    assert owned('sha256sum', deployment['remote']).split()[0] == NATIVE.encode()
    assert call('shell', 'pm', 'path', PKG).decode().strip() == 'package:'+deployment['apkPath']
    assert owned('stat', '-c', '%i', deployment['remote']).strip() == b'5525555'
    maps = owned('cat', '/proc/4086/maps')
    rows = [line.split() for line in maps.decode().splitlines()
            if '/files/runtime/liblsx4_executor_android.so' in line]
    assert rows and all(row[4] == '5525555' for row in rows)
    headers = [row for row in rows if int(row[2], 16) == 0 and 'x' in row[1]]
    assert len(headers) == 1
    base = int(headers[0][0].split('-')[0], 16)
    assert re.search(rb'topResumedActivity=.*app\.lsx4\.android/\.GameActivity',
                     call('shell', 'dumpsys', 'activity', 'activities'))
    assert b'TouchStatesByDisplay: <no displays touched>' in call('shell', 'dumpsys', 'input')
    assert not re.search(rb'lldb-server|screenrecord', call('shell', 'ps', '-A', '-o', 'PID,NAME,ARGS'))
    a.out.mkdir()
    (a.out/'maps.txt').write_bytes(maps)
    record = dict(owner=owner, native=NATIVE, buildId=BUILD_ID, offsets=OFFSETS,
                  entrySize=ENTRY, capacity=CAPACITY, base=hex(base),
                  started=datetime.datetime.now().isoformat(), samples=[],
                  scope='double-stable CPU journal entries, NOT atomic frame or GPU data',
                  fieldSemantics='vs/ps/cs are stage keys; address0/1 are op-overloaded; '
                                 'only graphics variants 3/4 use indirect argument/count addresses')
    began, total = time.monotonic(), 0

    def read(address, size):
        nonlocal total
        assert 0x10000 < address < 0x10000000000 and 0 < size <= 1024*1024
        total += size
        assert total <= 4*1024*1024 and time.monotonic()-began < 30
        data = owned('dd', 'if=/proc/4086/mem', 'bs=65536', f'skip={address}',
                     f'count={size}', 'iflag=skip_bytes,count_bytes', 'status=none')
        assert len(data) == size
        return data

    try:
        assert read(base, 4) == b'\x7fELF'
        for index in range(6):
            before = int.from_bytes(read(base+OFFSETS['sequence'], 8), 'little')
            first = read(base+OFFSETS['journal'], ENTRY*CAPACITY)
            second = read(base+OFFSETS['journal'], ENTRY*CAPACITY)
            after = int.from_bytes(read(base+OFFSETS['sequence'], 8), 'little')
            assert before <= after
            for suffix, data in (('a', first), ('b', second)):
                (a.out/f'journal-{index}-{suffix}.bin').write_bytes(data)
            rows = [row for row in decode(first, second) if row['sequence'] <= before]
            record['samples'].append(dict(index=index, at=datetime.datetime.now().isoformat(),
                sequenceBefore=before, sequenceAfter=after, entries=rows,
                firstSha256=hashlib.sha256(first).hexdigest(),
                secondSha256=hashlib.sha256(second).hexdigest()))
            if not after:
                record['status'] = 'journal-inactive-no-inference-about-draws'
                break
        identity()
        record.setdefault('status', 'captured')
    except Exception as exc:
        record['error'] = repr(exc)
        raise
    finally:
        record.update(totalReadBytes=total, elapsedSeconds=time.monotonic()-began,
                      finished=datetime.datetime.now().isoformat())
        (a.out/'record.json').write_text(json.dumps(record, indent=2))
    print(a.out)
    print(json.dumps({key: record[key] for key in ('status','totalReadBytes','elapsedSeconds')}))
    print('stable ops:', {op: sum(row['op'] == op for s in record['samples'] for row in s['entries'])
                         for op in range(1, 6)})


if __name__ == '__main__':
    main()
