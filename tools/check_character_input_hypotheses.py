"""Offline arithmetic discriminators on the retained faulty draw; never patches it."""
import argparse
import json
from pathlib import Path
import struct
import numpy as np

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('folder', type=Path)
p.add_argument('positions', type=Path)
a = p.parse_args()
files = {int(path.stem.split('-')[-2]): path.read_bytes() for path in a.folder.glob('*-gpu.bin')}
indices = np.frombuffer(files[99],'<u2').astype(np.int64)
actual = np.fromfile(a.positions,'<f4').reshape(-1,4)

unique, first = np.unique(indices,return_index=True)
observed = actual[first]
flat = np.frombuffer(files[8],'<f4')
world, projection = flat[52:68].reshape(4,4).T, flat[70:86].reshape(4,4).T
results = []

def model(label, *, stride=56, shifts=(0,0,0,0), indexfmt='<u2', mask=65535,
          weightorder=(0,1,2,3), boneorder=(0,1,2,3), weightmode='normal',
          bonestep=48):
    sample = unique[(unique>=2)&(unique<1000)]
    sample = sample[::max(1,len(sample)//80)]
    expected = observed[np.searchsorted(unique,sample)]
    try:
        pos=np.array([struct.unpack_from('<3f',files[1],int(v*stride+shifts[1])) for v in sample],dtype=np.float32)
        weights=np.array([struct.unpack_from('<4B',files[0],int(v*stride+shifts[0])) for v in sample],dtype=np.float32)[:,weightorder]/255
        boneids=np.array([np.frombuffer(files[2],indexfmt,count=4,offset=int(v*stride+shifts[2])) for v in sample])[:,boneorder]&mask
        if weightmode=='first': weights[:,1:]=0
        if weightmode=='ones': weights=(weights>0).astype(np.float32)
        if weightmode=='normalize': weights=weights/np.maximum(weights.sum(axis=1,keepdims=True),1e-30)
        skin=np.zeros_like(pos)
        for k in range(4):
            matrices=[]
            for b in boneids[:,k]:
                off=int(b)*bonestep+shifts[3]
                matrices.append(struct.unpack_from('<12f',files[5],off) if off>=0 and off+48<=len(files[5]) else [0]*12)
            mat=np.array(matrices,dtype=np.float32).reshape(-1,3,4)
            skin += (mat[:,:,:3]@pos[:,:,None]).squeeze(-1)*weights[:,k,None] + mat[:,:,3]*weights[:,k,None]
        transformed=np.concatenate((skin,np.ones((len(skin),1),dtype=np.float32)),axis=1)@world.T
        transformed[:,3]=1
        clip=transformed@projection.T
        delta=clip-expected
        if np.isfinite(delta).all():
            results.append(dict(hypothesis=label,mean_abs=float(np.abs(delta).mean()),
                                maximum=float(np.abs(delta).max())))
    except (ValueError,struct.error,OverflowError):
        pass

model('correct-inputs')
model('8bit-indices',indexfmt='u1')
model('truncate-bone-indices-8bit',mask=255)
model('first-weight-only',weightmode='first')
model('unweighted-active-bones',weightmode='ones')
model('missing-compensation',shifts=(-56,-4,-48,-4))
model('double-compensation',shifts=(56,4,48,4))
for step in (36,44,52,56,60,64): model(f'bone-stride-{step}',bonestep=step)
for stride in (32,40,44,48,52,60,64): model(f'vertex-stride-{stride}',stride=stride)
for component in range(4):
    for shift in range(-64,65,4):
        if shift==0: continue
        shifts=[0]*4; shifts[component]=shift
        model(f'shift-field-{component}-{shift}',shifts=shifts)
for i in range(4):
    order=tuple((i+k)%4 for k in range(4))
    model(f'weight-order-{order}',weightorder=order)
    model(f'bone-order-{order}',boneorder=order)
print(json.dumps(sorted(results,key=lambda x:x['mean_abs'])[:18],indent=2))
print('Repeated-index maximum disagreement:',max(float(np.abs(actual[indices==v]-observed[i]).max()) for i,v in enumerate(unique)))
