"""Compare shader-consumed values with separately retained post-draw input bytes."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import numpy as np

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('folder',type=Path)
p.add_argument('--mapping',type=Path,required=True)
p.add_argument('--out',type=Path)
p.add_argument('--related-mesh',type=Path,help='Search a retained different mesh for the actual consumed bytes')
p.add_argument('--gs-positions',type=Path,help='Actual same-draw GS position capture')
a=p.parse_args()
manifest=json.loads((a.folder/'manifest.json').read_text())
buffers={}
for item in manifest['files']:
    path=a.folder/Path(item['remote']).name
    if not path.name.endswith('-gpu.bin'):continue
    data=path.read_bytes()
    assert hashlib.sha256(data).hexdigest()==item['sha256']
    buffers[int(path.stem.split('-')[-2])]=data
operand_manifest=json.loads((a.folder/'operands-manifest.json').read_text())
raw=(a.folder/'operands.bin').read_bytes()
assert hashlib.sha256(raw).hexdigest()==operand_manifest['sha256']
rows=np.frombuffer(raw,'<u4').reshape(1077,128)
mapping=json.loads(a.mapping.read_text())
code=struct.unpack('<8042I',(a.folder/'selected-identity/vs.bin').read_bytes())
constants,access,load_index={},{},{}
at=5
while at<len(code):
    n,op=code[at]>>16,code[at]&65535
    w=code[at:at+n];assert n
    if op==43 and n==4:constants[w[2]]=w[3]
    if op==65:access[w[2]]=w[-1]
    if op==61 and w[3] in access and access[w[3]] in constants:
        load_index[w[2]]=constants[access[w[3]]]
    at+=n
push=(a.folder/'selected-identity/push.bin').read_bytes()
indices=np.frombuffer(buffers[99],'<u2')
vertices=np.unique(indices)
report={'vertices':len(vertices),'written_records':int(np.sum(rows[:,0]!=0xcdcdcdcd)),
        'wrong_vertex_ids':int(np.sum(rows[vertices,0]!=vertices)),'comparisons':{}}
def compare(name,slots,expected,mask=None):
    actual=rows[vertices][:,slots]
    expected=np.asarray(expected,dtype='<u4')
    diff=actual!=expected
    if mask is not None:diff&=np.asarray(mask)[:,None]
    where=np.argwhere(diff)
    report['comparisons'][name]={'mismatched_words':int(diff.sum()),
        'mismatched_vertices':int(diff.any(axis=1).sum()),
        'examples':[dict(vertex=int(vertices[v]),slot=int(slots[s]),
                         actual=f'{actual[v,s]:08x}',expected=f'{expected[v,s]:08x}') for v,s in where[:8]]}
compare('weights',[1],[[struct.unpack_from('<I',buffers[0],int(v)*56)[0]] for v in vertices])
compare('position_bits',[2,3,4],[struct.unpack_from('<3I',buffers[1],int(v)*56) for v in vertices])
compare('bone_indices',[5,6],[struct.unpack_from('<2I',buffers[2],int(v)*56) for v in vertices])
compare('push_offsets',list(range(14,22)),[list(push[84:92])]*len(vertices))
compare('push_ud',list(range(22,26)),[struct.unpack_from('<4I',push,32)]*len(vertices))
for b in range(4):
    expected=[];active=[]
    for v in vertices:
        bone=struct.unpack_from('<4H',buffers[2],int(v)*56)[b]
        weight=buffers[0][int(v)*56+b]
        active.append(weight!=0)
        expected.append(struct.unpack_from('<12I',buffers[5],bone*48) if weight else [0]*12)
    compare(f'bone_matrix_{b}',list(range(26+b*12,38+b*12)),expected,active)
flat_slots=[x for x in mapping if 74<=x['slot']<106]
flat_words=[struct.unpack_from('<I',buffers[8],load_index[x['ssa']]*4)[0] for x in flat_slots]
compare('flat_constants',[x['slot'] for x in flat_slots],[flat_words]*len(vertices))
clip=rows[vertices,10:14].copy().view('<f4')
report['clip']={'finite':bool(np.isfinite(clip).all()),'min':clip.min(axis=0).tolist(),'max':clip.max(axis=0).tolist()}
if a.gs_positions:
    gs=np.frombuffer(a.gs_positions.read_bytes(),'<u4').reshape(-1,4)
    assert len(gs)==len(indices)
    report['vs_to_gs']={'words':int(gs.size),'mismatches':int(np.sum(gs!=rows[indices,10:14]))}
if a.related_mesh:
    mesh=a.related_mesh.read_bytes()
    matches={}
    for name,slots in [('weights',[1]),('positions',[2,3,4]),('bone_indices',[5,6])]:



        sample=int(vertices[3]);pattern=rows[sample,slots].tobytes()
        candidates=[];found=mesh.find(pattern)
        while found>=0:
            base=found-sample*56;tested=equal=0
            for v in vertices:
                offset=base+int(v)*56
                if offset<0 or offset+len(pattern)>len(mesh):continue
                tested+=1;equal+=mesh[offset:offset+len(pattern)]==rows[v,slots].tobytes()
            candidates.append(dict(relative_base=base,tested=tested,matching=equal))
            found=mesh.find(pattern,found+1)
        matches[name]=sorted(candidates,key=lambda x:x['matching'],reverse=True)[:4]
    report['related_mesh']={'path':str(a.related_mesh),'sha256':hashlib.sha256(mesh).hexdigest(),'matches':matches}
output=json.dumps(report,indent=2)
if a.out:
    with a.out.open('x',encoding='utf-8') as f:
        f.write(output+'\n')
print(output)
