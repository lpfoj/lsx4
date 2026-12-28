"""Prepare one private VS calculation from the actual bad draw, no game writes."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import math
import re
from audit_captured_skinning import f32

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('folder',type=Path)
p.add_argument('out',type=Path)
p.add_argument('--compensations-from',type=Path)
p.add_argument('--push-from',type=Path,help='Exact selected-draw push capture, padded only outside PushData')
a=p.parse_args()
manifest=json.loads((a.folder/'manifest.json').read_text())
buffers={}
sequences=set()
for record in manifest['files']:
    name=Path(record['remote']).name
    if not name.endswith('-gpu.bin'): continue
    data=(a.folder/name).read_bytes()
    assert hashlib.sha256(data).hexdigest()==record['sha256']
    buffers[int(name.split('-')[-2])]=data
    sequences.add(int(name.split('-')[-3]))
assert set(buffers)=={*range(9),99}
assert len(sequences)==1
sequence=next(iter(sequences))
flat=struct.unpack('<86I',buffers[8])
world=struct.unpack('<16f',buffers[8][52*4:68*4])
projection=struct.unpack('<16f',buffers[8][70*4:86*4])
bones=list(struct.iter_unpack('<12f',buffers[5]))
expected=[]
for v in range(1077):
    pos=struct.unpack_from('<3f',buffers[1],v*56)
    weights=struct.unpack_from('<4B',buffers[0],v*56)
    ids=struct.unpack_from('<4H',buffers[2],v*56)
    model=[0.0]*3
    for b,w in zip(ids,weights):
        if not w: continue
        assert b<len(bones)
        for row in range(3):
            m=bones[b][row*4:row*4+4]
            value=f32(math.fma(pos[0],m[0],m[3]))
            value=f32(math.fma(pos[1],m[1],value))
            value=f32(math.fma(pos[2],m[2],value))
            model[row]=f32(math.fma(value,f32(w/255),model[row]))
    transformed=[]
    for row in range(3):
        x=f32(math.fma(world[row+8],model[2],world[row+12]))
        x=f32(math.fma(world[row+4],model[1],x))
        transformed.append(f32(math.fma(world[row],model[0],x)))
    for row in range(4):
        x=f32(math.fma(projection[row+8],transformed[2],projection[row+12]))
        x=f32(math.fma(projection[row+4],transformed[1],x))
        expected.append(f32(math.fma(projection[row],transformed[0],x)))
push=bytearray(128)
struct.pack_into('<4I',push,32,*flat[2:6])


if a.compensations_from:
    seen=set()
    for line in a.compensations_from.read_text(errors='replace').splitlines():
        if f'[EXECUTOR_CHARACTER_INPUTS] retired epoch=1 draw={sequence} ' not in line: continue
        fields=dict(re.findall(r'(\w+)=([^ ]+)',line))
        slot=int(fields['slot'])
        if slot==99: continue
        offset=int(fields['compensation'])
        assert slot<9 and offset<64 and slot not in seen
        seen.add(slot)
        push[84+slot]=offset
        buffers[slot]=bytes([0xcd])*offset+buffers[slot]
    assert seen==set(range(9))
if a.push_from:
    assert a.compensations_from, 'Actual push offsets require compensated payloads'
    exact=a.push_from.read_bytes()
    assert len(exact)==120
    assert exact[84:93]==push[84:93], 'Metadata/push compensation disagree'
    push[:len(exact)]=exact
a.out.mkdir(exist_ok=False)
with (a.out/'inputs.bin').open('xb') as stream:
    stream.write(b'ORDERVS1'+struct.pack('<II',1077,9)+push)
    for slot in range(9):
        stream.write(struct.pack('<I',len(buffers[slot]))+buffers[slot])
    stream.write(struct.pack('<'+'f'*len(expected),*expected))
with (a.out/'fixture.json').open('x') as stream:
    json.dump(dict(scope=__doc__,source=str(a.folder),vertices=1077,
                   inputs_sha256=hashlib.sha256((a.out/'inputs.bin').read_bytes()).hexdigest()),stream,indent=2)
print(a.out)
