import struct
import unittest
from tools.ps5_raw_perf_samples import samples


def recording(abi=2, extra_bit=0, dynamic=16):
    flags = sum(1 << b for b in (0, 1, 2, 5, 6, 7, 8, 12, 13, 16)) | extra_bit
    mask = (1 << 22) | (1 << 31) | (1 << 32)
    attr = bytearray(152)
    struct.pack_into('<Q', attr, 24, flags)
    struct.pack_into('<Q', attr, 80, mask)
    payload = struct.pack('<10Q', 7, 0x808700, 123 | (456 << 32), 19, 23, 2, 29, 2, 11, 13)
    payload += struct.pack('<Q', abi)
    if abi: payload += struct.pack('<3Q', 0x20000, 0x30000, 0x808700)
    payload += struct.pack('<Q', 16)+bytes(range(16))+struct.pack('<Q', dynamic)
    record = struct.pack('<IHH', 9, 2, 8+len(payload))+payload
    header = struct.pack('<13Q', int.from_bytes(b'PERFILE2', 'little'), 104, 152,
                         104, 152, 256, len(record), 0, 0, 0, 0, 0, 0)
    return header+attr+record


class RawPerfSamples(unittest.TestCase):
    def test_real_field_order_and_partial_stack(self):
        row, = list(samples(recording(dynamic=12)))
        self.assertEqual((row['pid'], row['tid'], row['ip'], row['period']), (123, 456, 0x808700, 29))
        self.assertEqual(row['regs'], {22: 0x20000, 31: 0x30000, 32: 0x808700})
        self.assertEqual(row['stack'], bytes(range(12)))

    def test_missing_abi_has_no_register_values(self):
        row, = list(samples(recording(abi=0)))
        self.assertEqual(row['regs'], {})

    def test_unknown_fields_truncation_and_invalid_dynamic_size_are_rejected(self):
        for raw in (recording(extra_bit=1 << 11), recording()[:-1], recording(dynamic=17)):
            with self.assertRaises(AssertionError): list(samples(raw))


if __name__ == '__main__': unittest.main()
