"""Bounded passive BB3/BB4a pipeline/Info linkage audit; never a GPU draw snapshot.

Exact live run and native are pinned. Reads only, no debugger, pause, capture arm,
counter reset or target write. Layout independently checked in this ELF's DWARF.
Two matching reads reduce races but cannot establish GPU submission ordering.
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

SDK = Path(r'C:\Users\Litesav\AppData\Local\Android\Sdk')
PKG = 'app.lsx4.android'
SERIAL = '10AG263F1B001HM'
PID, START, INODE = 41234, '3819157', '5525555'
NATIVE = '0a8e59c2aa2f4e54bc86c928ce8610c6d6409aa17fb0b8bdb7c1c74d3db60573'
BUILD_ID = 'da4335a684a06a3513227d0592a2b275943eae23'
APK = '879bdaad967b0106b9e5008295275d365dcd664f4b38baf7320f7fa6522e85ab'


def u64(blob, offset=0):
    return struct.unpack_from('<Q', blob, offset)[0]


def ptr(blob, offset=0):
    return u64(blob, offset) & 0xffffffffff


def permutation_key(shader, index):
    return (shader ^ (index + 0x9e3779b9 + (shader << 12) + (shader >> 4))) & ((1 << 64) - 1)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run', type=Path, required=True)
    p.add_argument('--candidate', type=Path, required=True)
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--bb4a', action='store_true',
                   help='Pin BB4a PID19807/start4220636, independently verified USB relaunch')
    p.add_argument('--resource-fixture', action='store_true',
                   help='Also freeze bounded last CPU resources of ca23 p0; not an atomic draw')
    p.add_argument('--captured-index-fixture', action='store_true',
                   help='Read the immutable ca23 index asset identified in BB2 seq1403')
    p.add_argument('--captured-5745-fixture', action='store_true',
                   help='Read the different mesh/index asset of BB2 seq2113 and2856; no GPU proof')
    a = p.parse_args()


    global PID, START
    if a.bb4a:
        PID, START = 19807, '4220636'
        assert a.run.name == 'order-alias-access-20261015-bb4a'
    assert not a.out.exists()
    owner = json.loads((a.run / 'identity.json').read_text())
    assert (owner['pid'], owner['start'], owner['serial'], owner['title']) == (
        PID, START, SERIAL, 'CUSA00785')
    deployment = json.loads((a.candidate / 'native-deployment.json').read_text())
    assert deployment['sha256'] == NATIVE and deployment['expectedApkSha256'] == APK
    native = a.candidate / 'liblsx4_executor_android.so'
    assert hashlib.sha256(native.read_bytes()).hexdigest() == NATIVE
    readelf = SDK / 'ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin/llvm-readelf.exe'
    for source in (native, native.with_name(native.name + '.symbols')):
        notes = subprocess.check_output([str(readelf), '-n', str(source)], timeout=20)
        assert re.findall(rb'Build ID: ([0-9a-f]+)', notes) == [BUILD_ID.encode()]
    adb = [str(SDK / 'platform-tools/adb.exe'), '-s', SERIAL]

    def call(*parts):
        return subprocess.check_output(adb + list(parts), timeout=15)

    def app(*parts):
        return call('exec-out', 'run-as', PKG, *parts)

    def identity():
        assert call('shell', 'getprop', 'ro.serialno').strip() == SERIAL.encode()
        assert call('shell', 'pidof', PKG + ':game').strip() == str(PID).encode()
        stat = app('cat', f'/proc/{PID}/stat').decode()
        fields = stat[stat.rindex(') ') + 2:].split()
        assert fields[19] == START and fields[0] not in ('T', 't', 'Z')
        assert app('cat', f'/proc/{PID}/cmdline').split(b'\0')[0] == (PKG + ':game').encode()
        assert re.search(rb'TracerPid:\s+0\n', app('cat', f'/proc/{PID}/status'))

    identity()
    assert app('sha256sum', deployment['remote']).split()[0] == NATIVE.encode()
    assert call('shell', 'pm', 'path', PKG).decode().strip() == 'package:' + deployment['apkPath']
    assert call('shell', 'sha256sum', deployment['apkPath']).split()[0] == APK.encode()
    assert app('stat', '-c', '%i', deployment['remote']).strip() == INODE.encode()
    maps = app('cat', f'/proc/{PID}/maps')
    rows = [r.split() for r in maps.decode().splitlines()
            if '/files/runtime/liblsx4_executor_android.so' in r]
    assert rows and all(r[4] == INODE for r in rows)
    headers = [r for r in rows if int(r[2], 16) == 0 and 'x' in r[1]]
    assert len(headers) == 1
    base = int(headers[0][0].split('-')[0], 16)
    assert re.search(rb'topResumedActivity=.*app\.lsx4\.android/\.GameActivity',
                     call('shell', 'dumpsys', 'activity', 'activities'))
    assert re.search(rb'TouchStatesByDisplay:\s*<no displays touched>', call('shell', 'dumpsys', 'input'))
    assert not re.search(rb'lldb-server|screenrecord', call('shell', 'ps', '-A', '-o', 'PID,NAME,ARGS'))
    power = call('shell', 'dumpsys', 'power').decode()
    uptime_ms = float(call('shell', 'cat', '/proc/uptime').split()[0]) * 1000
    touch = re.search(r'mLastUserActivityTime\(excludingAttention\)=(\d+)', power)
    assert touch and uptime_ms - int(touch[1]) > 30000, 'Recent user activity; do not interfere'
    a.out.mkdir()
    (a.out / 'maps.txt').write_bytes(maps)
    record = dict(owner=owner, native=NATIVE, build_id=BUILD_ID, apk=APK,
                  apk_path=deployment['apkPath'], inode=INODE, base=hex(base),
                  started=datetime.datetime.now().isoformat(),
                  scope='passive CPU pipeline key/Info linkage; NOT atomic draw or GPU proof',
                  modules=[], pipelines=[])
    started, total = time.monotonic(), 0

    def read(address, size):
        nonlocal total
        assert 0x10000 < address < 0x10000000000 and 0 < size <= 1048576
        total += size
        assert total <= 8 * 1048576 and time.monotonic() - started < 35
        result = app('dd', f'if=/proc/{PID}/mem', 'bs=65536', f'skip={address}',
                     f'count={size}', 'iflag=skip_bytes,count_bytes', 'status=none')
        assert len(result) == size
        return result

    def table(address, stride, maximum):
        header = read(address + 32, 16)
        buckets, count = ptr(header), u64(header, 8)
        assert 0 < count <= maximum
        length = count * stride
        data = b''.join(read(buckets + at, min(1048576, length - at))
                        for at in range(0, length, 1048576))
        assert header == read(address + 32, 16), 'Table resized while reading'
        return header, buckets, data

    try:
        assert read(base, 4) == b'\x7fELF'
        gpu = ptr(read(base + 0x3ffee50, 8))
        raster = ptr(read(gpu + 305264, 8))
        cache = raster + 96152
        program_header, _, programs = table(cache + 728, 24, 16384)
        infos = {}
        for shader in (0xca23f108, 0x03c48db6):
            matches = [ptr(programs, at + 16) for at in range(0, len(programs), 24)
                       if struct.unpack_from('<h', programs, at)[0] >= 0
                       and u64(programs, at + 8) == shader]
            assert len(matches) == 1, f'Shader {shader:x} not uniquely present'
            vector = read(matches[0] + 3736, 16)
            begin, count = ptr(vector), u64(vector, 8)
            assert 0 < count <= 16
            modules = read(begin, count * 1808)
            for index in range(count):
                info = ptr(modules, index * 1808 + 1800)
                assert u64(read(info + 3144, 8)) == shader
                key = permutation_key(shader, index)
                infos[key] = info
                record['modules'].append(dict(shader=hex(shader), permutation=index,
                                              key=hex(key), info=hex(info)))
            assert vector == read(matches[0] + 3736, 16)
        assert program_header == read(cache + 728 + 32, 16)
        header, buckets, graphics = table(cache + 888, 408, 8192)
        record['graphics_capacity'] = len(graphics) // 408
        for at in range(0, len(graphics), 408):
            if struct.unpack_from('<h', graphics, at + 4)[0] < 0:
                continue
            key = graphics[at + 8:at + 400]
            vs, fs = u64(key, 24), u64(key)
            if vs not in infos or vs >> 32 != permutation_key(0xca23f108, 0) >> 32:
                continue
            pipeline = ptr(graphics, at + 400)
            if not pipeline:
                continue
            first = read(pipeline + 144, 457)
            second = read(pipeline + 144, 457)
            row = dict(address=hex(pipeline), vs_key=hex(vs), fs_key=hex(fs),
                       hash=hex(u64(first, 592 - 144)),
                       geometry_interpolation=bool(first[600 - 144]),
                       key_matches=first[200 - 144:592 - 144] == key,
                       consecutive_reads_equal=first == second,
                       bucket_unchanged=graphics[at:at + 408] == read(buckets + at, 408),
                       vs_info=hex(ptr(first, 24)), fs_info=hex(ptr(first)),
                       vs_matches_permutation=ptr(first, 24) == infos[vs],
                       fs_matches_permutation=(ptr(first) == infos[fs] if fs in infos else None))
            record['pipelines'].append(row)
        assert header == read(cache + 888 + 32, 16), 'Graphics table resized'
        if a.resource_fixture:



            info_address = infos[permutation_key(0xca23f108, 0)]
            fields = read(info_address, 3736)
            lease = ptr(fields, 3216)
            vector_address = lease if lease else info_address + 3192
            vector = read(vector_address, 24)
            begin, end = ptr(vector), ptr(vector, 8)
            assert end - begin == 344, 'Unexpected ca23 p0 flattened layout'
            flat = read(begin, end - begin)
            count = u64(fields, 1280)
            assert 0 < count <= 40
            fixture = dict(info=hex(info_address), lease=hex(lease),
                           flat=list(struct.unpack('<86I', flat)), descriptors=[])
            record['resource_fixture'] = fixture
            for slot in range(count):
                at = slot * 32
                sharp = struct.unpack_from('<I', fields, at)[0]
                kind = struct.unpack_from('<I', fields, at + 24)[0]
                row = dict(slot=slot, sharp=sharp, kind=kind, written=bool(fields[at + 29]))
                fixture['descriptors'].append(row)
                if kind != 0:
                    continue
                inline = fields[at + 8:at + 24]
                is_inline = struct.unpack_from('<I', inline, 8)[0] != 0
                if not is_inline:
                    assert sharp + 4 <= 86
                raw = inline if is_inline else flat[sharp * 4:sharp * 4 + 16]
                low, high, records, control = struct.unpack('<4I', raw)
                address, stride = low | ((high & 255) << 32), (high >> 16) & 0x3fff
                if is_inline and address != 1:
                    address += u64(fields, 3632)
                size = records * (stride or 1)
                row.update(address=hex(address), stride=stride, records=records,
                           size=size, control=hex(control), inline=is_inline)
                if not (0 < size <= 262144 and address > 0x10000):
                    row['skipped'] = 'outside bounded fixture limit'
                    continue
                data, second = read(address, size), read(address, size)
                path = a.out / f'ca23-p0-resource-{slot}.bin'
                path.write_bytes(data)
                row.update(path=str(path), sha256=hashlib.sha256(data).hexdigest(),
                           consecutive_reads_equal=data == second)


            mesh = [d for d in fixture['descriptors'] if d.get('stride') == 56]
            assert len(mesh) == 6 and len({d['records'] for d in mesh}) == 1
            lo = min(int(d['address'], 16) for d in mesh)
            last = max(int(d['address'], 16) for d in mesh)
            assert last - lo < 56
            size = mesh[0]['records'] * 56
            if size <= 1048576:
                data, second = read(lo, size), read(lo, size)
                path = a.out / 'ca23-p0-interleaved-mesh.bin'
                path.write_bytes(data)
                fixture['mesh'] = dict(address=hex(lo), size=size, path=str(path),
                                       sha256=hashlib.sha256(data).hexdigest(),
                                       consecutive_reads_equal=data == second)
            fixture['flat_still_equal'] = flat == read(begin, 344)
            fixture['vector_still_equal'] = vector == read(vector_address, 24)
            fixture['storage_still_equal'] = fields[3192:3232] == read(info_address + 3192, 40)
            fixture['metadata_still_equal'] = fields[:1288] == read(info_address, 1288)
        if a.captured_index_fixture:


            mesh = read(0x2a4d92e74, 515984)
            assert hashlib.sha256(mesh).hexdigest() == (
                'a1624a016ef9457b0770b7869ff8ab5cc561fbe2b793759e598d00c338edb2c2')
            data = read(0x2a4e12b14, 7440)
            second = read(0x2a4e12b14, 7440)
            expected_prefix = struct.pack('<16I', *(
                0x01f801f9, 0x01f901fb, 0x01fc01fb, 0x01fb01fe,
                0x020001f8, 0x01fb01fc, 0x01fe01fb, 0x01fb01ff,
                0x020001ff, 0x02160215, 0x02160217, 0x02180215,
                0x0218021c, 0x02180215, 0x0219021c, 0x0219021a))
            assert data == second and data[:64] == expected_prefix
            indices = struct.unpack('<3720H', data)
            assert max(indices) < 9214
            path = a.out / 'ca23-p0-captured-indices.bin'
            path.write_bytes(data)
            longest = (0.0, 0, 0)
            degenerate = 0
            for i in range(0, len(indices), 3):
                triangle = indices[i:i + 3]
                degenerate += len(set(triangle)) != 3
                for first, last in zip(triangle, triangle[1:] + triangle[:1]):
                    p0 = struct.unpack_from('<3f', mesh, first * 56)
                    p1 = struct.unpack_from('<3f', mesh, last * 56)
                    distance = sum((x - y) ** 2 for x, y in zip(p0, p1)) ** .5
                    longest = max(longest, (distance, first, last))
            record['captured_indices'] = dict(
                scope='BB2 seq1403 asset reread; NOT live GPU indices or atomic draw',
                path=str(path), sha256=hashlib.sha256(data).hexdigest(),
                double_equal=True, historical_prefix_equal=True,
                mesh_sha256=hashlib.sha256(mesh).hexdigest(),
                count=len(indices), minimum=min(indices), maximum=max(indices),
                unique=len(set(indices)), degenerate_triangles=degenerate,
                maximum_bind_pose_edge=longest)
        if a.captured_5745_fixture:



            address, vertex_count, stride = 0x2a4cc24e4, 13616, 56
            index_address, index_count = 0x2a4d7f446, 5745
            mesh, mesh_second = read(address, vertex_count * stride), read(address, vertex_count * stride)
            indices_raw = read(index_address, index_count * 2)
            indices_second = read(index_address, index_count * 2)
            mesh_prefix = struct.pack('<16I', *(
                0x3d3c8a49, 0x3fe80d8d, 0xbc203218, 0xffffffff,
                0x37da251e, 0, 0x3f327da4, 0x3f33f630,
                0x3e0fb69c, 0xb0ea3576, 0xbc00bb6a, 0x01b6013f,
                0x01ae01ba, 0x63550e39, 0x3d609a15, 0x3fe22d22))
            index_prefix = struct.pack('<16I', *(
                0x0005000c, 0x000d0003, 0x000c0005, 0x0001000d,
                0x000e0005, 0x000d0001, 0x000d000e, 0x000d0011,
                0x0010000c, 0x000d0011, 0x00100010, 0x000f000c,
                0x00100011, 0x00100008, 0x0007000f, 0x00100008))
            assert mesh == mesh_second and indices_raw == indices_second
            assert mesh[:64] == mesh_prefix and indices_raw[:64] == index_prefix
            values = struct.unpack('<5745H', indices_raw)
            assert max(values) < vertex_count
            positions = [struct.unpack_from('<3f', mesh, i * stride) for i in range(vertex_count)]
            invalid_bones, weight_sums = [], {}
            for i in range(vertex_count):
                bones = struct.unpack_from('<4H', mesh, i * stride + 44)
                weights = mesh[i * stride + 52:i * stride + 56]
                weight_sums[sum(weights)] = weight_sums.get(sum(weights), 0) + 1
                if any(b >= 457 for b, w in zip(bones, weights) if w):
                    invalid_bones.append(i)
            longest = (0.0, 0, 0)
            for at in range(0, len(values), 3):
                triangle = values[at:at + 3]
                for first, last in zip(triangle, triangle[1:] + triangle[:1]):
                    distance = sum((x-y)**2 for x, y in zip(positions[first], positions[last]))**.5
                    longest = max(longest, (distance, first, last))
            saved = {}
            for name, data in (('mesh', mesh), ('indices', indices_raw)):
                path = a.out / f'ca23-5745-{name}.bin'
                path.write_bytes(data)
                saved[name] = dict(path=str(path), sha256=hashlib.sha256(data).hexdigest())
            record['captured_5745_fixture'] = dict(
                scope='CPU asset from historical clean/striped captures; NOT live GPU draw',
                address=hex(address), index_address=hex(index_address),
                vertex_count=vertex_count, index_count=index_count,
                double_equal=True, both_historical_prefixes_equal=True,
                minimum_index=min(values), maximum_index=max(values), unique_indices=len(set(values)),
                maximum_bind_pose_edge=longest, invalid_active_bones=invalid_bones,
                weight_sums=weight_sums, files=saved)
        identity()
        record['status'] = 'captured-not-gpu-proof'
    except Exception as exc:
        record['error'] = repr(exc)
        raise
    finally:
        record.update(total_read_bytes=total, elapsed_seconds=time.monotonic() - started,
                      finished=datetime.datetime.now().isoformat())
        (a.out / 'record.json').write_text(json.dumps(record, indent=2))
    print(json.dumps(record, indent=2))


if __name__ == '__main__':
    main()
