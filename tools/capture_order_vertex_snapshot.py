"""One bounded resource read from the exact owned running The Order process.

No emulator rebuild, capture-budget reset, input, marker change, or restart.
Uses app-owned /proc/PID/mem reads, never attaches or stops the process. The
separate LLDB layout inspection is offline only. Verify ownership before/after.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import struct
import time


def read_running(adb_base, owner, mappings, output, bridges_only=False, observer_state=False,
                 captured_indices=None, ring_state=False):
    """Snapshot only verified retained program data; no process stop or debugger.

    Offsets are the exact DWARF layout independently inspected with order-layout
    for pinned native 3db7effe, NOT guessed from target memory. Concurrent data
    can change: record double-read equality, never claim an atomic draw capture.
    """
    began = time.monotonic()
    total = 0
    record = dict(owner=owner, scope='running retained CPU data; NOT atomic draw/GPU data', modules=[])

    def read(address, size):
        nonlocal total
        assert 0x10000 < address < 0x10000000000 and 0 < size <= 1024 * 1024
        assert time.monotonic() - began < 40
        total += size
        assert total < 8 * 1024 * 1024
        blob = subprocess.check_output(adb_base + ['exec-out', 'run-as', 'app.lsx4.android',
            'dd', f'if=/proc/{owner["pid"]}/mem', 'bs=65536', f'skip={address}', f'count={size}',
            'iflag=skip_bytes,count_bytes', 'status=none'], timeout=5)
        assert len(blob) == size, (hex(address), size, len(blob))
        return blob

    def pointer(blob, offset=0):
        return struct.unpack_from('<Q', blob, offset)[0] & 0xffffffffff

    def save(address, size, label):
        blob = read(address, size)
        verify = read(address, size)
        path = output.with_name(output.stem + '-' + label + '.bin')
        with path.open('xb') as file:
            file.write(blob)
        return dict(address=hex(address), size=size, path=str(path),
                    sha256=hashlib.sha256(blob).hexdigest(),
                    second_sha256=hashlib.sha256(verify).hexdigest(),
                    consecutive_reads_equal=blob == verify)

    try:
        headers = [line.split() for line in mappings.decode().splitlines()
                   if '/files/runtime/liblsx4_executor_android.so' in line and int(line.split()[2], 16) == 0]
        assert len(headers) == 1
        base = int(headers[0][0].split('-')[0], 16)
        assert read(base, 4) == b'\x7fELF'
        if captured_indices:


            assert captured_indices.name == f'frame-probe-{owner["pid"]}-9.txt'
            metadata = captured_indices.read_text()
            assert 'END completed=1' in metadata
            geometry = re.findall(r'^GEOMETRY seq=5880 .*$', metadata, re.M)
            index = re.findall(r'^GEOMETRY_CPU seq=5880 role=index .*$', metadata, re.M)
            assert len(geometry) == len(index) == 1
            fields = dict(item.split('=', 1) for item in index[0].split()[1:])
            assert fields['address'] == '0x2a5957b14' and fields['size'] == '5820'
            assert fields['stride'] == '2' and fields['sampled'] == '64'
            record['scope'] = 'later double-read of captured index range; NOT atomic draw/GPU data'
            record['metadata_sha256'] = hashlib.sha256(captured_indices.read_bytes()).hexdigest()
            result = save(int(fields['address'], 16), int(fields['size']), 'indices')
            blob = Path(result['path']).read_bytes()
            assert result['consecutive_reads_equal']
            prefix = struct.pack('<16I', *(int(w, 16) for w in fields['raw'].split(',')))
            assert blob[:64] == prefix, 'Captured index prefix changed'
            indices = struct.unpack('<2910H', blob)
            record['indices'] = dict(result, count=len(indices), minimum=min(indices),
                maximum=max(indices), unique=len(set(indices)),
                out_of_vertex_range=sum(i >= 1876 for i in indices),
                final_vertex_references=indices.count(1875),
                degenerate_triangles=sum(len(set(indices[i:i+3])) < 3
                                         for i in range(0, len(indices), 3)))
            record['status'] = 'captured-index-range'
            print(json.dumps(record['indices']))
            return
        if observer_state:


            values = read(base+0x8034670, 12)
            guards = read(base+0x8034810, 24)
            record['scope'] = 'read-only observer initialization state, no target writes'
            record['observer'] = {
                name: dict(value=values[index*4], guard=list(guards[index*8:index*8+8]))
                for index, name in enumerate(('composition_only', 'images_only', 'enabled'))}
            assert values == read(base+0x8034670, 12)
            assert guards == read(base+0x8034810, 24)
            record['status'] = 'captured-observer-state'
            print(json.dumps(record['observer']))
            return
        gpu = pointer(read(base + 0x3ffde50, 8))
        raster = pointer(read(gpu + 305264, 8))
        if ring_state:


            address = raster + 40 + 2160
            offsets = dict(size_bytes=16, offset=144, mapped_size=152,
                current_watch_cursor=184, wait_cursor=232, requested_bytes=328,
                request_count=336, wrap_count=360, forced_wait_count=368,
                failed_request_count=376)
            record['scope'] = 'read-only running utility-ring telemetry; NOT atomic draw ownership'
            record['ring_address'] = hex(address)


            descriptor_offsets = dict(batches_started=73032, batches_retired=73040,
                batches_canceled=73048, initial_tick=73104, max_tick_lag=73112)
            def descriptor_counters():
                raw = read(raster + 40 + 73016, 104)
                return dict(active=bool(raw[0]), **{
                    key: struct.unpack_from('<Q', raw, offset-73016)[0]
                    for key, offset in descriptor_offsets.items()})
            record['descriptor_before'] = descriptor_counters()
            record['samples'] = []
            for index in range(6):
                raw = read(address, 384)
                row = {key: struct.unpack_from('<Q', raw, offset)[0]
                       for key, offset in offsets.items()}
                assert 0 < row['size_bytes'] <= 1024*1024*1024
                assert row['offset'] <= row['size_bytes']
                row['elapsed'] = time.monotonic()-began
                record['samples'].append(row)
                if index != 5:
                    time.sleep(.5)
            record['descriptor_after'] = descriptor_counters()
            record['status'] = 'captured-ring-state'
            print(json.dumps(record['samples']))
            print(json.dumps({key: record[key] for key in ('descriptor_before', 'descriptor_after')}))
            return
        ht = read(raster + 96128 + 728, 80)
        buckets, count = pointer(ht, 32), struct.unpack_from('<Q', ht, 40)[0]
        assert 0 < count <= 16384
        table = read(buckets, count * 24)
        record['cache_keys'] = [hex(struct.unpack_from('<Q', table, at+8)[0])
                                for at in range(0, len(table), 24)
                                if struct.unpack_from('<h', table, at)[0] >= 0]
        if bridges_only:
            record['scope'] = 'retained immutable VS/FS bridge modules; NOT live GPU resource bytes'
            for shader_hash in (0x65470535, 0x14819dbf):
                matches = [pointer(table, at+16) for at in range(0, len(table), 24)
                           if struct.unpack_from('<h', table, at)[0] >= 0 and
                           struct.unpack_from('<Q', table, at+8)[0] == shader_hash]
                assert len(matches) == 1
                program = read(matches[0], 3760)
                start = pointer(program, 3736)
                count = struct.unpack_from('<Q', program, 3744)[0]
                assert 0 < count <= 16
                modules = read(start, count * 1808)
                for index in range(count):
                    info_addr = pointer(modules, index*1808+1800)
                    info = read(info_addr, 3248)
                    assert struct.unpack_from('<Q', info, 3144)[0] == shader_hash
                    shared = pointer(info, 3232)
                    entry = dict(shader=hex(shader_hash), permutation=index, info=hex(info_addr))
                    record['modules'].append(entry)
                    if not shared:
                        entry['bridge'] = None
                        continue
                    vector = read(shared, 24)
                    begin, end = pointer(vector), pointer(vector, 8)
                    assert 20 <= end-begin <= 1024*1024 and (end-begin)%4 == 0
                    entry['bridge'] = save(begin, end-begin, f'{shader_hash:08x}-p{index}-bridge')
                    assert entry['bridge']['consecutive_reads_equal'], 'Immutable shader changed during read'
                    assert vector == read(shared, 24)
                    assert info[3232:3248] == read(info_addr+3232, 16)
                    blob = Path(entry['bridge']['path']).read_bytes()
                    assert blob[:4] == b'\x03\x02\x23\x07'
            record['status'] = 'captured-immutable-bridges'
            return
        found = [pointer(table, at+16) for at in range(0, len(table), 24)
                 if struct.unpack_from('<h', table, at)[0] >= 0 and
                 struct.unpack_from('<Q', table, at+8)[0] == 0x65470535]
        assert len(found) == 1, found
        program = read(found[0], 19312)
        assert struct.unpack_from('<Q', program, 3144)[0] == 0x65470535
        record['program_base'] = hex(pointer(program, 3632))
        record['snapshot_count'] = struct.unpack_from('<Q', program, 19296)[0]
        record['snapshots'] = []
        for at in range(18240, 19264, 8):
            address = pointer(program, at)
            if not address:
                continue
            snapshot = read(address, 705)
            lo, hi = pointer(snapshot, 72), pointer(snapshot, 80)
            row = dict(slot=(at-18240)//8, valid=bool(snapshot[704]), bytes=hi-lo)
            if hi-lo == 408:
                row['flat'] = list(struct.unpack('<102I', read(lo, 408)))
            record['snapshots'].append(row)
            if len(record['snapshots']) == 4:
                break
        start, count = pointer(program, 3736), struct.unpack_from('<Q', program, 3744)[0]
        assert 0 < count <= 16
        modules = read(start, count * 1808)
        record.update(program=hex(found[0]), module_count=count)
        saved = {}
        for index in range(count):
            info_addr = pointer(modules, index * 1808 + 1800)
            info = read(info_addr, 3736)
            assert struct.unpack_from('<Q', info, 3144)[0] == 0x65470535
            lease = pointer(info, 3216)
            vector = read(lease, 24) if lease else info[3192:3216]
            begin, end = pointer(vector), pointer(vector, 8)
            entry = dict(index=index, info=hex(info_addr), lease=bool(lease), flat_bytes=end-begin)
            record['modules'].append(entry)
            assert 0 <= end-begin <= 16384
            if end-begin != 408:
                entry['skipped'] = 'not the captured flattened layout'
                continue
            flat = read(begin, 408)
            entry['flat'] = list(struct.unpack('<102I', flat))
            if not any(flat):
                entry['skipped'] = 'retained flattened payload is all zero; not a live draw proof'
                continue
            descriptors = []
            entry['descriptors'] = descriptors
            for slot, sharp in enumerate((40, 16, 44, 52, 32, 36, 60, 64, 48, 20, 24, 28)):
                low, high, records, control = struct.unpack_from('<4I', flat, sharp*4)
                address, stride = low | ((high & 255) << 32), (high >> 16) & 0x3fff
                assert stride == (48 if slot == 6 else 36 if slot == 7 else 64)
                assert 0 < records <= 16384
                row = dict(slot=slot, sharp=sharp, address=hex(address), stride=stride,
                           records=records, control=hex(control))
                descriptors.append(row)
                if slot in (6, 7):
                    key = (address, records*stride)
                    if key not in saved:
                        saved[key] = save(*key, f'm{index}-bone{slot}')
                    row['data'] = saved[key]
            vertex = [d for d in descriptors if d['slot'] not in (6, 7)]
            lo = min(int(d['address'], 16) for d in vertex)
            hi = max(int(d['address'], 16) + d['records']*d['stride'] for d in vertex)
            key = (lo, hi-lo)
            if key not in saved:
                saved[key] = save(*key, f'm{index}-vertices')
            entry['vertices'] = saved[key]
            entry['flat_still_equal'] = flat == read(begin, 408)
            entry['info_storage_still_equal'] = info[3192:3232] == read(info_addr+3192, 40)
        record['status'] = 'captured'
    except Exception as exc:
        record['error'] = repr(exc)
        raise
    finally:
        record.update(total_read_bytes=total, elapsed_seconds=time.monotonic()-began)
        with output.open('x') as file:
            json.dump(record, file, indent=2)
    print(json.dumps({key: record.get(key) for key in ('status', 'error', 'module_count', 'total_read_bytes', 'elapsed_seconds')}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--label', required=True)
    parser.add_argument('--read-running', action='store_true')
    parser.add_argument('--bridges-only', action='store_true',
                        help='Read only the immutable target VS/FS bridge modules, not resources')
    parser.add_argument('--observer-state', action='store_true',
                        help='Read pinned diagnostic initialization flags; never modify them')
    parser.add_argument('--captured-indices', type=Path,
                        help='Read only the index range identified by the completed AZ2 epoch9 capture')
    parser.add_argument('--ring-state', action='store_true',
                        help='Read bounded utility ring telemetry without changing or stopping it')
    args = parser.parse_args()
    assert re.fullmatch(r'[a-z0-9-]{1,40}', args.label)
    package = 'app.lsx4.android'
    sdk = Path(r'C:\Users\Litesav\AppData\Local\Android\Sdk')
    ndk = sdk / 'ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64'
    adb_base = [str(sdk / 'platform-tools/adb.exe'), '-s', '10AG263F1B001HM']
    owner_file = args.run / 'identity.json'
    owner = json.loads(owner_file.read_text())
    assert owner['title'] == 'CUSA00785' and owner['serial'] == '10AG263F1B001HM'
    native = args.candidate / 'liblsx4_executor_android.so'
    symbols = args.candidate / 'liblsx4_executor_android.so.symbols'
    expected_hash = '3db7effe3c42f835f12f3c6c482518abb47ed3018e771161d2de0395f83c34d5'
    assert hashlib.file_digest(native.open('rb'), 'sha256').hexdigest() == expected_hash
    build_ids = []
    for path in (native, symbols):
        notes = subprocess.check_output([str(ndk / 'bin/llvm-readelf.exe'), '-n', str(path)], timeout=20)
        build_ids.append(re.findall(rb'Build ID: ([0-9a-f]+)', notes))
    assert len(build_ids[0]) == 1 and build_ids[0] == build_ids[1], build_ids
    output = args.run / ('vertex-snapshot-' + args.label + '.json')
    maps = output.with_suffix('.maps.txt')
    preflight = output.with_suffix('.preflight.json')
    assert not any(path.exists() for path in (output, maps, preflight))

    def adb(*parts):
        return subprocess.check_output(adb_base + list(parts), timeout=15)

    def identity():
        assert adb('shell', 'getprop', 'ro.serialno').strip() == b'10AG263F1B001HM'
        stat = adb('exec-out', 'run-as', package, 'cat', f'/proc/{owner["pid"]}/stat').decode()
        fields = stat[stat.rindex(') ') + 2:].split()
        assert fields[19] == owner['start']
        assert adb('exec-out', 'run-as', package, 'cat', f'/proc/{owner["pid"]}/cmdline').split(b'\0')[0] == (package + ':game').encode()
        return fields[0]

    assert identity() not in ('T', 't', 'Z')
    status = adb('exec-out', 'run-as', package, 'cat', f'/proc/{owner["pid"]}/status').decode()
    assert re.search(r'^TracerPid:\s+0$', status, re.M)
    focus = adb('shell', 'dumpsys', 'activity', 'activities').decode(errors='replace')
    assert re.search(r'topResumedActivity=.*app\.lsx4\.android/\.GameActivity', focus)
    touch = adb('shell', 'dumpsys', 'input').decode(errors='replace')
    assert re.search(r'TouchStatesByDisplay:\s*<no displays touched>', touch)
    forwards = adb('forward', '--list')
    assert b'tcp:50417' not in forwards
    processes = adb('shell', 'ps', '-A', '-o', 'PID,NAME,ARGS').decode(errors='replace')
    assert not re.search(r'lldb-server|screenrecord|manual-interpolation-roundtrip', processes)
    native_sha = adb('exec-out', 'run-as', package, 'sha256sum', 'files/runtime/liblsx4_executor_android.so').decode().split()[0]
    assert native_sha == expected_hash
    mappings = adb('exec-out', 'run-as', package, 'cat', f'/proc/{owner["pid"]}/maps')
    executable = [line for line in mappings.decode().splitlines()
                  if '/files/runtime/liblsx4_executor_android.so' in line and 'r-x' in line]
    assert executable and all(line.split()[4] == '3129551' for line in executable)
    package_path = adb('shell', 'pm', 'path', package).decode().strip()
    assert package_path == 'package:/data/app/~~EeP4oZlYkFd8GnGwQXhWOQ==/app.lsx4.android-iu672Eblnte0lqGHkzs8PA==/base.apk'
    with maps.open('xb') as file:
        file.write(mappings)
    with preflight.open('x') as file:
        json.dump(dict(owner=owner, native_sha=native_sha, build_id=build_ids[0][0].decode(),
                       executable_mappings=executable, package_path=package_path,
                       utc=time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())), file, indent=2)

    assert sum((args.bridges_only, args.observer_state, bool(args.captured_indices), args.ring_state)) <= 1
    read_running(adb_base, owner, mappings, output, args.bridges_only, args.observer_state,
                 args.captured_indices, args.ring_state)
    assert identity() not in ('T', 't', 'Z'), 'Owned process did not resume'
    status = adb('exec-out', 'run-as', package, 'cat', f'/proc/{owner["pid"]}/status').decode()
    assert re.search(r'^TracerPid:\s+0$', status, re.M), 'Debugger remains attached'
    print('owned process preserved; no debugger, stop, breakpoint, input or target write')


if __name__ == '__main__':
    main()
