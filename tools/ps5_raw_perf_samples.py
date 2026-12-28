"""Read bounded standard perf samples retaining ARM64 registers/user stack.

The field order is the perf_event ABI in the installed NDK's linux/perf_event.h.
No unwinder, inferred guest registers or process modification is involved.
"""
import struct


def samples(data):
    assert data[:8] == b'PERFILE2' and len(data) >= 104
    header = struct.unpack_from('<13Q', data)
    attr_offset, attr_size = header[3:5]
    assert attr_size == header[2] and attr_size >= 112
    sample_type = struct.unpack_from('<Q', data, attr_offset+24)[0]
    mask = struct.unpack_from('<Q', data, attr_offset+80)[0]

    supported = sum(1 << b for b in (0, 1, 2, 3, 5, 6, 7, 8, 9, 12, 13, 16))
    assert not sample_type & ~supported, hex(sample_type)
    assert sample_type & (1 << 12) and sample_type & (1 << 13), 'Recording discarded user registers/stack'
    assert mask and not mask >> 33, 'Only actual ARM64 integer registers supported'
    begin, size = header[5:7]
    assert begin+size <= len(data)
    offset = begin
    while offset < begin+size:
        kind, misc, record_size = struct.unpack_from('<IHH', data, offset)
        assert record_size >= 8 and offset+record_size <= begin+size
        end = offset+record_size
        if kind == 9:
            cursor = offset+8
            def q():
                nonlocal cursor
                assert cursor+8 <= end
                value = struct.unpack_from('<Q', data, cursor)[0]
                cursor += 8
                return value
            row = dict(misc=misc)
            if sample_type & (1 << 16): row['identifier'] = q()
            for bit, name in ((0, 'ip'), (1, 'pid_tid'), (2, 'time'), (3, 'address'),
                              (6, 'id'), (9, 'stream_id'), (7, 'cpu_reserved'), (8, 'period')):
                if sample_type & (1 << bit): row[name] = q()
            if 'pid_tid' in row:
                row['pid'], row['tid'] = row['pid_tid'] & 0xffffffff, row['pid_tid'] >> 32
            if sample_type & (1 << 5):
                count = q()
                assert count <= (end-cursor)//8
                cursor += count*8
            abi = q()
            assert abi in (0, 2), 'Not an ARM64 register sample'
            row['regs'] = {i: q() for i in range(33) if mask & (1 << i)} if abi else {}
            count = q()
            assert count <= end-cursor
            row['stack'] = data[cursor:cursor+count]
            cursor += count
            if count:
                dynamic = q()
                assert dynamic <= count
                row['stack'] = row['stack'][:dynamic]
            assert cursor == end, (cursor, end)
            yield row
        offset = end
    assert offset == begin+size
