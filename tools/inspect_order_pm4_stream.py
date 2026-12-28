"""Read one trace-named PM4 stream twice; no stop, writes or atomic-frame claim."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess

p = argparse.ArgumentParser()
p.add_argument('--run', type=Path, required=True)
p.add_argument('--trace', type=Path, required=True)
p.add_argument('--address', type=lambda x: int(x, 0), required=True)
p.add_argument('--out', type=Path, required=True)
a = p.parse_args()
owner = json.loads((a.run/'identity.json').read_text())
assert owner['title'] == 'CUSA00785' and owner['pid'] == 27443 and owner['start'] == '2944944'
trace = a.trace.read_text()
assert f' {owner["pid"]} ' in trace and f'stream={a.address:#x} ' in trace
adb = [r'C:\Users\Litesav\AppData\Local\Android\Sdk\platform-tools\adb.exe', '-s', owner['serial']]
def call(*cmd):
    return subprocess.check_output(adb+list(cmd), timeout=10)
def read(*cmd):
    return call('exec-out', 'run-as', 'app.lsx4.android', *cmd)
def identity():
    assert call('shell', 'getprop', 'ro.serialno').strip() == b'10AG263F1B001HM'
    data = read('cat', f'/proc/{owner["pid"]}/stat').decode()
    assert data[data.rindex(') ')+2:].split()[19] == owner['start']
    assert read('cat', f'/proc/{owner["pid"]}/cmdline').split(b'\0')[0] == b'app.lsx4.android:game'
identity()
assert read('sha256sum', 'files/runtime/liblsx4_executor_android.so').split()[0] == b'f3f47144e536552507537e8a3af944195516e64e7e56e28dfa1401c3941eed4b'
assert 0x100000000 < a.address < 0x400000000
def block():
    return read('dd', f'if=/proc/{owner["pid"]}/mem', 'bs=4096', f'skip={a.address}',
                'count=4096', 'iflag=skip_bytes,count_bytes', 'status=none')
for attempt in range(3):
    data, verify = block(), block()
    if len(data) == 4096 and data == verify:
        break
assert len(data) == 4096 and data == verify, 'Concurrent command content changed'
identity()
words = struct.unpack('<1024I', data)
registers = {}
packets, draws = [], []
at = 0
while at < len(words) and len(packets) < 256:
    header = words[at]
    if header == 0x80000000:
        at += 1
        continue
    if header >> 30 != 3:
        break
    length = ((header >> 16) & 0x3fff)+2
    if at+length > len(words):
        break
    opcode = (header >> 8) & 255
    payload = words[at+1:at+length]
    if opcode == 0x76 and len(payload) >= 2:
        first = payload[0] & 0xffff
        registers.update((first+i, value) for i, value in enumerate(payload[1:]))
    def program(reg):
        return ((registers.get(reg, 0) | ((registers.get(reg+1, 0) & 255) << 32)) << 8)
    row = dict(word=at, opcode=hex(opcode), size=length)
    if opcode in (0x25, 0x27, 0x2d, 0x2e, 0x35, 0x36, 0x38, 0x39):
        row.update(vs=hex(program(0x48)), ps=hex(program(8)), payload=list(payload))
        draws.append(row)
    packets.append(row)
    at += length
assert draws, 'Not a recognized draw stream'
a.out.mkdir(exist_ok=False)
(a.out/'stream.bin').write_bytes(data)
record = dict(owner=owner, address=hex(a.address), trace=str(a.trace),
              scope='later consecutive identical CPU stream reads; NOT captured-frame atomic evidence',
              sha256=hashlib.sha256(data).hexdigest(), packets=len(packets), stopped_word=at,
              draws=draws)
(a.out/'stream.json').write_text(json.dumps(record, indent=2))
print(json.dumps(record, indent=2))
