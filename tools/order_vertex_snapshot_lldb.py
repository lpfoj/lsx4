"""Bounded read-only CPU-side snapshot of the retained The Order VS resources.

LLDB command, not an emulator component. No expressions, breakpoints, target
calls, register/memory writes, or guest state substitution. A retained module's
last flattened data is NOT an exact draw/GPU-content capture. Always detach.
"""
import hashlib
import json
import shlex
import struct
import time
from pathlib import Path
import lldb


def field(ty, name):
    ty = ty.GetCanonicalType()
    for member in ty.fields:
        if member.name == name:
            return member.GetOffsetInBytes(), member.type.GetCanonicalType()
    for base in ty.bases:
        try:
            offset, child = field(base.type, name)
            return base.GetOffsetInBytes() + offset, child
        except KeyError:
            pass
    raise KeyError((ty.GetName(), name))


def layout(target):
    gpu = target.FindFirstType('AmdGpu::Liverpool')
    raster = target.FindFirstType('Vulkan::Rasterizer')
    cache = target.FindFirstType('Vulkan::PipelineCache')
    program = target.FindFirstType('Vulkan::Program')
    module = target.FindFirstType('Vulkan::Program::Module')
    info = target.FindFirstType('Shader::Info')
    buffer_cache = target.FindFirstType('VideoCore::BufferCache')
    stream = target.FindFirstType('VideoCore::StreamBuffer')
    _, map_type = field(cache, 'program_cache')
    ht_off, ht = field(map_type, 'm_ht')
    buckets_off, buckets = field(ht, 'm_buckets')
    bucket = buckets.GetPointeeType()
    _, module_list = field(program, 'modules')
    holder_off, holder = field(module_list, 'm_holder')
    vec = field(info, 'flattened_ud_buf')[1]
    pair = ht.GetTemplateArgumentType(0)
    result = dict(
        gpu_raster=field(gpu, 'rasterizer')[0],
        raster_cache=field(raster, 'pipeline_cache')[0],
        cache_programs=field(cache, 'program_cache')[0] + ht_off,
        buckets=buckets_off, bucket_count=field(ht, 'm_bucket_count')[0],
        bucket_size=bucket.GetByteSize(), bucket_value=field(bucket, 'm_value')[0],
        bucket_dist=field(bucket, 'm_dist_from_ideal_bucket')[0],
        pair_key=field(pair, 'first')[0], pair_ptr=field(pair, 'second')[0],
        modules=field(program, 'modules')[0],
        modules_start=holder_off + field(holder, 'm_start')[0],
        modules_size=holder_off + field(holder, 'm_size')[0],
        module_size=module.GetByteSize(), module_info=field(module, 'info')[0],
        info_hash=field(info, 'pgm_hash')[0],
        info_bridge=field(info, 'geometry_bridge_spirv')[0],
        info_logical_stage=field(info, 'l_stage')[0],
        info_flat=field(info, 'flattened_ud_buf')[0],
        info_lease=field(info, 'flattened_ud_lease')[0],
        vector_begin=field(vec, '__begin_')[0], vector_end=field(vec, '__end_')[0],
        raster_buffers=field(raster, 'buffer_cache')[0],
        buffer_stream=field(buffer_cache, 'stream_buffer')[0],
        descriptor_fields={name: field(buffer_cache, name)[0] for name in (
            'descriptor_snapshot_batches_started', 'descriptor_snapshot_batches_retired',
            'descriptor_snapshot_batches_canceled', 'descriptor_snapshot_max_tick_lag',
            'descriptor_snapshot_batch_initial_tick', 'descriptor_snapshot_batch_active')},
        stream_size=stream.GetByteSize(),
        stream_fields={name: field(stream, name)[0] for name in (
            'size_bytes', 'offset', 'mapped_size', 'requested_bytes', 'request_count',
            'wrap_count', 'forced_wait_count', 'failed_request_count',
            'current_watch_cursor', 'current_watches', 'previous_watches', 'wait_cursor')})
    assert pair.GetByteSize() == 16 and field(pair, 'second')[1].GetByteSize() == 8
    assert field(info, 'flattened_ud_lease')[1].GetByteSize() == 16
    assert 16 <= result['bucket_size'] <= 64
    return result


def inspect(debugger, command, result, internal_dict):
    result.PutCString(json.dumps(layout(debugger.GetSelectedTarget()), sort_keys=True))


def capture(debugger, command, result, internal_dict):
    owner_path, symbols_path, maps_path, output_path = map(Path, shlex.split(command))
    owner = json.loads(owner_path.read_text())
    assert owner['title'] == 'CUSA00785' and owner['serial'] == '10AG263F1B001HM'
    assert not output_path.exists()


    debugger.SetAsync(False)
    target = debugger.CreateTargetWithFileAndArch(str(symbols_path), 'aarch64')
    process = None
    record = dict(owner=owner, scope='retained CPU resources; NOT exact draw or GPU data',
                  modules=[], reads=[])
    began = time.monotonic()
    total = 0
    try:
        error = lldb.SBError()
        process = target.ConnectRemote(debugger.GetListener(), 'connect://127.0.0.1:50417', 'gdb-remote', error)
        assert error.Success() and process.GetProcessID() == owner['pid'], str(error)
        if process.GetState() != lldb.eStateStopped:
            assert process.Stop().Success()
            stop_deadline = time.monotonic() + 5
            while process.GetState() != lldb.eStateStopped and time.monotonic() < stop_deadline:
                time.sleep(0.02)
        assert process.GetState() == lldb.eStateStopped
        deadline = time.monotonic() + 15
        offsets = layout(target)
        global_gpu = target.FindFirstGlobalVariable('liverpool')
        assert global_gpu.IsValid() and 'unique_ptr<AmdGpu::Liverpool' in global_gpu.GetTypeName()
        headers = [line.split() for line in maps_path.read_text().splitlines()
                   if line.endswith('/files/runtime/liblsx4_executor_android.so')
                   and int(line.split()[2], 16) == 0]
        assert len(headers) == 1
        base = int(headers[0][0].split('-')[0], 16)
        assert target.SetModuleLoadAddress(target.GetModuleAtIndex(0), base).Success()
        record.update(layout=offsets, native_mapping=headers[0])

        def read(address, size):
            nonlocal total
            assert time.monotonic() < deadline, 'Read deadline exceeded'
            assert 0x10000 < address < 0x10000000000 and 0 < size <= 1024 * 1024
            total += size
            assert total <= 4 * 1024 * 1024, 'Read budget exceeded'
            err = lldb.SBError()
            blob = process.ReadMemory(address, size, err)
            assert err.Success() and len(blob) == size, (hex(address), size, str(err))
            return blob

        def integer(address, width=8):
            return int.from_bytes(read(address, width), 'little')

        def save(address, size, label):
            blob = read(address, size)
            path = output_path.with_name(output_path.stem + '-' + label + '.bin')
            with path.open('xb') as file:
                file.write(blob)
            row = dict(address=hex(address), size=size, path=str(path),
                       sha256=hashlib.sha256(blob).hexdigest())
            record['reads'].append(row)
            return row

        assert read(base, 4) == b'\x7fELF'


        globals_found = target.FindSymbols('liverpool', lldb.eSymbolTypeData)
        assert globals_found.GetSize() == 1
        global_offset = globals_found.GetContextAtIndex(0).GetSymbol().GetStartAddress().GetFileAddress()
        assert global_offset == 0x3ffde50
        record['global_gpu'] = hex(base + global_offset)
        gpu = integer(base + global_offset) & 0xffffffffff
        raster = integer(gpu + offsets['gpu_raster']) & 0xffffffffff
        table = raster + offsets['raster_cache'] + offsets['cache_programs']
        buckets = integer(table + offsets['buckets']) & 0xffffffffff
        count = integer(table + offsets['bucket_count'])
        assert 0 < count <= 16384
        table_bytes = read(buckets, count * offsets['bucket_size'])
        found = []
        for at in range(0, len(table_bytes), offsets['bucket_size']):
            distance = struct.unpack_from('<h', table_bytes, at + offsets['bucket_dist'])[0]
            value_at = at + offsets['bucket_value']
            key = struct.unpack_from('<Q', table_bytes, value_at + offsets['pair_key'])[0]
            if distance >= 0 and key == 0x65470535:
                found.append(struct.unpack_from('<Q', table_bytes, value_at + offsets['pair_ptr'])[0])
        assert len(found) == 1, ('program matches', found)
        program = found[0] & 0xffffffffff
        assert integer(program + offsets['info_hash']) == 0x65470535
        modules = program + offsets['modules']
        start = integer(modules + offsets['modules_start']) & 0xffffffffff
        module_count = integer(modules + offsets['modules_size'])
        assert 0 < module_count <= 16
        record.update(gpu=hex(gpu), raster=hex(raster), program=hex(program), module_count=module_count)


        sharp_indices = (40, 16, 44, 52, 32, 36, 60, 64, 48, 20, 24, 28)
        saved = {}
        for index in range(module_count):
            info_addr = integer(start + index * offsets['module_size'] + offsets['module_info']) & 0xffffffffff
            assert info_addr and integer(info_addr + offsets['info_hash']) == 0x65470535
            lease = integer(info_addr + offsets['info_lease']) & 0xffffffffff
            vector = lease or info_addr + offsets['info_flat']
            begin = integer(vector + offsets['vector_begin']) & 0xffffffffff
            end = integer(vector + offsets['vector_end']) & 0xffffffffff
            assert 0 <= end - begin <= 16384 and (end - begin) % 4 == 0
            entry = dict(index=index, info=hex(info_addr), lease=bool(lease), flat_bytes=end-begin)
            record['modules'].append(entry)
            if end - begin != 408:
                entry['skipped'] = 'not the captured flattened layout'
                continue
            flat = read(begin, end - begin)
            entry['flat'] = list(struct.unpack('<102I', flat))
            descriptors = []
            entry['descriptors'] = descriptors
            for slot, sharp in enumerate(sharp_indices):
                low, high, records, control = struct.unpack_from('<4I', flat, sharp * 4)
                address = low | ((high & 255) << 32)
                stride = (high >> 16) & 0x3fff
                size = records * stride
                row = dict(slot=slot, sharp=sharp, address=hex(address), stride=stride,
                           records=records, control=hex(control))
                descriptors.append(row)
                assert stride == (48 if slot == 6 else 36 if slot == 7 else 64)
                assert 0 < records <= 16384 and 0 < size <= 1024 * 1024


                if slot in (6, 7):
                    key = (address, size)
                    if key not in saved:
                        saved[key] = save(address, size, f'm{index}-bone{slot}')
                    row['data'] = saved[key]
            vertex = [row for row in descriptors if row['slot'] not in (6, 7)]
            lo = min(int(row['address'], 16) for row in vertex)
            hi = max(int(row['address'], 16) + row['records'] * row['stride'] for row in vertex)
            assert hi - lo <= 1024 * 1024
            key = (lo, hi-lo)
            if key not in saved:
                saved[key] = save(lo, hi-lo, f'm{index}-vertices')
            entry['vertices'] = saved[key]
        record['status'] = 'captured'
    except Exception as exc:
        record['error'] = repr(exc)
        raise
    finally:
        if process and process.IsValid():
            detached = process.Detach()
            record['detach'] = dict(success=detached.Success(), error=str(detached))
        record.update(total_read_bytes=total, elapsed_seconds=time.monotonic()-began)
        with output_path.open('x') as file:
            json.dump(record, file, indent=2)
        result.PutCString(json.dumps({key: record.get(key) for key in
                                     ('status', 'error', 'module_count', 'total_read_bytes', 'elapsed_seconds', 'detach')}))


def __lldb_init_module(debugger, internal_dict):
    debugger.HandleCommand('command script add -f order_vertex_snapshot_lldb.inspect order-layout')



