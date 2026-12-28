"""Read retained VS/FS bridges on explicitly pinned runs, without stopping them.

No capture arm, counter reset, debugger attachment or target write. Flat data is
only the last retained CPU value; never an atomic draw or GPU-resource proof.
Offsets below were independently read from this build's offline DWARF using
order_vertex_snapshot_lldb.py. The old 3db7 reader is deliberately not repinned.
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


NATIVE = 'f3f47144e536552507537e8a3af944195516e64e7e56e28dfa1401c3941eed4b'
BUILD_ID = '44fdadd8a081485db45aaa3008d8c4d1e4894a4e'
BB2_NATIVE = '0a8e59c2aa2f4e54bc86c928ce8610c6d6409aa17fb0b8bdb7c1c74d3db60573'
BB2_BUILD_ID = 'da4335a684a06a3513227d0592a2b275943eae23'
BC_NATIVE = 'fb786bf8f981f1e6f517f19044b6779b1b9b70ee1b6e0d13531b0f168f17fc5e'
BC_BUILD_ID = '2cb2d2a37670f792dc3b487eb66ab6d633990d3f'
BC_APK = '879bdaad967b0106b9e5008295275d365dcd664f4b38baf7320f7fa6522e85ab'
PKG = 'app.lsx4.android'
SDK = Path(r'C:\Users\Litesav\AppData\Local\Android\Sdk')
LAYOUT = dict(liverpool=0x3ffee50, gpu_raster=305264, raster_cache=96152,
              cache_programs=728, buckets=32, bucket_count=40, bucket_size=24,
              bucket_dist=0, pair_key=8, pair_ptr=16, modules=3736,
              modules_start=0, modules_size=8, module_size=1808, module_info=1800,
              info_hash=3144, info_flat=3192, info_lease=3216, info_bridge=3232)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run', required=True, type=Path)
    p.add_argument('--candidate', required=True, type=Path)
    p.add_argument('--out', required=True, type=Path)
    p.add_argument('--bb2-direct', action='store_true',
                   help='Exact BB2 profile, retained ca23f108/03c48db6 modules only')
    p.add_argument('--bc-character', action='store_true',
                   help='Exact BC profile, unexamined retained f418cff8 character VS only')
    p.add_argument('--route-telemetry', action='store_true',
                   help='Read bounded non-atomic allocation counters instead of shader modules')
    p.add_argument('--binding-audit', action='store_true',
                   help='Passively sample last cached binding lists; no GPU/draw proof')
    a = p.parse_args()
    assert not (a.route_telemetry and a.binding_audit)
    assert not a.bb2_direct or not (a.route_telemetry or a.binding_audit)
    assert not a.bc_character or not (a.bb2_direct or a.route_telemetry or a.binding_audit)


    expected_pid, expected_start, expected_inode, native_sha, build_id, shaders = (
        (4086, '3424674', '5525555', BB2_NATIVE, BB2_BUILD_ID, (0xca23f108, 0x03c48db6))
        if a.bb2_direct else
        (27443, '2944944', '5843158', NATIVE, BUILD_ID, (0xad441fb1, 0x96b4876f)))
    if a.bc_character:



        expected_pid, expected_start, expected_inode, native_sha, build_id, shaders = (
            39527, '4766140', '5841131', BC_NATIVE, BC_BUILD_ID, (0xf418cff8,))
    assert not a.out.exists()
    owner = json.loads((a.run/'identity.json').read_text())
    assert (owner['pid'], owner['start'], owner['title'], owner['serial']) == (
        expected_pid, expected_start, 'CUSA00785', '10AG263F1B001HM')
    deployment = json.loads((a.candidate/'native-deployment.json').read_text())
    assert deployment['status'] == 'loaded-verified-not-gameplay-acceptance'
    assert deployment['sha256'] == native_sha
    native = a.candidate/'liblsx4_executor_android.so'
    assert hashlib.sha256(native.read_bytes()).hexdigest() == native_sha
    ndk = SDK/'ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin'
    for source in (native, native.with_name(native.name+'.symbols')):
        notes = subprocess.check_output([str(ndk/'llvm-readelf.exe'), '-n', str(source)], timeout=20)
        assert re.findall(rb'Build ID: ([0-9a-f]+)', notes) == [build_id.encode()]
    adb = [str(SDK/'platform-tools/adb.exe'), '-s', owner['serial']]

    def call(*parts):
        return subprocess.check_output(adb+list(parts), timeout=15)

    def read_file(*parts):
        return call('exec-out', 'run-as', PKG, *parts)

    def identity():
        assert call('shell', 'getprop', 'ro.serialno').strip() == owner['serial'].encode()
        assert call('shell', 'pidof', PKG+':game').strip() == str(expected_pid).encode()
        raw = read_file('cat', f'/proc/{expected_pid}/stat').decode()
        fields = raw[raw.rindex(') ')+2:].split()
        assert fields[19] == owner['start'] and fields[0] not in ('T', 't', 'Z')
        assert read_file('cat', f'/proc/{expected_pid}/cmdline').split(b'\0')[0] == (PKG+':game').encode()
        assert re.search(rb'TracerPid:\s+0\n', read_file('cat', f'/proc/{expected_pid}/status'))

    identity()
    assert read_file('sha256sum', deployment['remote']).split()[0] == native_sha.encode()
    assert call('shell', 'pm', 'path', PKG).decode().strip() == 'package:'+deployment['apkPath']
    if a.bc_character:
        assert call('shell', 'sha256sum', deployment['apkPath']).split()[0] == BC_APK.encode()
    assert read_file('stat', '-c', '%i', deployment['remote']).strip() == expected_inode.encode()
    maps = read_file('cat', f'/proc/{expected_pid}/maps')
    rows = [r.split() for r in maps.decode().splitlines() if '/files/runtime/liblsx4_executor_android.so' in r]
    assert rows and all(r[4] == expected_inode for r in rows)
    headers = [r for r in rows if int(r[2], 16) == 0 and 'x' in r[1]]
    assert len(headers) == 1
    base = int(headers[0][0].split('-')[0], 16)
    assert re.search(rb'topResumedActivity=.*app\.lsx4\.android/\.GameActivity',
                     call('shell', 'dumpsys', 'activity', 'activities'))
    assert re.search(rb'TouchStatesByDisplay:\s*<no displays touched>', call('shell', 'dumpsys', 'input'))
    assert not re.search(rb'lldb-server|screenrecord', call('shell', 'ps', '-A', '-o', 'PID,NAME,ARGS'))
    record = dict(owner=owner, native=native_sha, build_id=build_id, base=hex(base), layout=LAYOUT,
                  started=datetime.datetime.now().isoformat(), modules=[],
                  scope='immutable retained modules and last CPU flat data; NOT atomic draw/GPU data')
    a.out.mkdir()
    (a.out/'maps.txt').write_bytes(maps)
    started, total = time.monotonic(), 0

    def read(address, size):
        nonlocal total
        assert 0x10000 < address < 0x10000000000 and 0 < size <= 1048576
        total += size
        assert total <= 8*1048576 and time.monotonic()-started < 35
        result = read_file('dd', f'if=/proc/{expected_pid}/mem', 'bs=65536', f'skip={address}',
                           f'count={size}', 'iflag=skip_bytes,count_bytes', 'status=none')
        assert len(result) == size
        return result

    def u64(blob, at=0):
        return struct.unpack_from('<Q', blob, at)[0]

    def ptr(blob, at=0):
        return u64(blob, at) & 0xffffffffff

    def save_vector(shared, label, maximum, immutable):
        vector = read(shared, 24)
        begin, end = ptr(vector), ptr(vector, 8)
        assert 0 <= end-begin <= maximum and (end-begin) % 4 == 0
        if end == begin:
            return dict(size=0)
        data, second = read(begin, end-begin), read(begin, end-begin)
        stable = data == second and vector == read(shared, 24)
        assert not immutable or stable, 'Immutable module changed'
        if immutable:
            assert data[:4] == b'\x03\x02\x23\x07'
        path = a.out/(label+'.bin')
        path.write_bytes(data)
        return dict(path=str(path), address=hex(begin), size=len(data),
                    sha256=hashlib.sha256(data).hexdigest(), consecutive_reads_equal=stable,
                    nonzero=sum(b != 0 for b in data))

    try:
        assert read(base, 4) == b'\x7fELF'
        gpu = ptr(read(base+LAYOUT['liverpool'], 8))
        raster = ptr(read(gpu+LAYOUT['gpu_raster'], 8))
        if a.binding_audit:


            record['scope'] = 'passive double-read cached bindings; NOT an atomic draw'
            record['binding_samples'] = []
            for _ in range(30):
                first = read(raster+315504, 1288)
                second = read(raster+315504, 1288)
                count = u64(first, 1280)
                assert count <= 40
                stable = count == u64(second, 1280) and first[:count*32] == second[:count*32]
                row = dict(at=datetime.datetime.now().isoformat(), count=count, stable=stable)
                if stable:
                    row['bindings'] = [dict(zip(
                        ('address', 'size', 'descriptor', 'push', 'alignment', 'access'),
                        struct.unpack_from('<Q4IQ', first, at)))
                        for at in range(0, count*32, 32)]
                    row['overlap_write_then_read'] = [
                        (i, j) for i, x in enumerate(row['bindings'])
                        for j, y in enumerate(row['bindings'])
                        if i < j and x['access'] & 0x40 and y['access'] == 0x20
                        and max(x['address'], y['address']) <
                            min(x['address']+x['size'], y['address']+y['size'])]
                record['binding_samples'].append(row)
            identity()
            record['status'] = 'captured-binding-samples'
            return
        if a.route_telemetry:


            cache = raster + 40
            record['scope'] = 'non-atomic live allocation counters; NOT a draw/GPU snapshot'
            record['samples'] = []
            for _ in range(6):
                counters = read(cache+72768, 352)
                stream = read(cache+2160, 384)
                record['samples'].append(dict(
                    at=datetime.datetime.now().isoformat(),
                    usage_order=['vertex', 'index', 'uniform', 'storage', 'indirect', 'hle'],
                    attempts=list(struct.unpack_from('<6Q', counters, 0)),
                    renamed=list(struct.unpack_from('<6Q', counters, 48)),
                    batches=u64(counters, 73032-72768),
                    retired=u64(counters, 73040-72768),
                    canceled=u64(counters, 73048-72768),
                    max_tick_lag=u64(counters, 73112-72768),
                    arena_bytes=u64(counters, 73024-72768),
                    stream_size=u64(stream, 16), stream_offset=u64(stream, 144),
                    stream_requests=u64(stream, 336), stream_wraps=u64(stream, 360)))
                time.sleep(0.3)
            identity()
            record['status'] = 'captured-telemetry'
            return
        table_address = raster+LAYOUT['raster_cache']+LAYOUT['cache_programs']
        header = read(table_address, 80)
        buckets, count = ptr(header, 32), u64(header, 40)
        assert 0 < count <= 16384
        table = read(buckets, count*24)
        for shader in shaders:
            matches = [ptr(table, at+16) for at in range(0, len(table), 24)
                       if struct.unpack_from('<h', table, at)[0] >= 0 and u64(table, at+8) == shader]
            assert len(matches) == 1
            program = read(matches[0]+3736, 16)
            begin, count = ptr(program), u64(program, 8)
            assert 0 < count <= 16
            modules = read(begin, count*1808)
            for index in range(count):
                info = ptr(modules, index*1808+1800)
                fields = read(info+3144, 104)
                assert u64(fields) == shader
                entry = dict(shader=hex(shader), permutation=index, info=hex(info))
                record['modules'].append(entry)
                bridge = ptr(fields, 3232-3144)
                assert bridge, 'No retained bridge'
                entry['bridge'] = save_vector(bridge, f'{shader:08x}-p{index}-bridge', 1048576, True)
                lease = ptr(fields, 3216-3144)
                flat = lease if lease else info+3192
                entry['flat'] = save_vector(flat, f'{shader:08x}-p{index}-flat', 16384, False)
                entry['info_storage_stable'] = fields[48:] == read(info+3192, 56)
            assert program == read(matches[0]+3736, 16)
        assert header[32:48] == read(table_address+32, 16)
        identity()
        record['status'] = 'captured'
    except Exception as exc:
        record['error'] = repr(exc)
        raise
    finally:
        record.update(total_read_bytes=total, elapsed_seconds=time.monotonic()-started,
                      finished=datetime.datetime.now().isoformat())
        (a.out/'record.json').write_text(json.dumps(record, indent=2))
    print(json.dumps(record, indent=2))


if __name__ == '__main__':
    main()
