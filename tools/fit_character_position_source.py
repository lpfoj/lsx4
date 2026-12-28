"""Offline source discriminator; fits are evidence, never game state or fixes."""
import argparse
from pathlib import Path
import json
import struct
import numpy as np

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('folder',type=Path)
p.add_argument('positions',type=Path)
a=p.parse_args()
f={int(x.stem.split('-')[-2]):x.read_bytes() for x in a.folder.glob('*-gpu.bin')}
idx=np.frombuffer(f[99],'<u2')
unique,first=np.unique(idx,return_index=True)
actual=np.fromfile(a.positions,'<f4').reshape(-1,4)[first].astype('f8')
flat=np.frombuffer(f[8],'<f4').astype('f8')
world=flat[52:68].reshape(4,4).T
proj=flat[70:86].reshape(4,4).T
pos=np.array([struct.unpack_from('<3f',f[1],int(v)*56) for v in unique])
weights=np.array([struct.unpack_from('<4B',f[0],int(v)*56) for v in unique])/255.
ids=np.array([struct.unpack_from('<4H',f[2],int(v)*56) for v in unique])
bones=np.frombuffer(f[5],'<f4').reshape(-1,3,4).astype('f8')
skin=np.zeros_like(pos)
for k in range(4):
    valid=weights[:,k]>0
    skin[valid]+=np.einsum('nij,nj->ni',bones[ids[valid,k]],np.c_[pos[valid],np.ones(valid.sum())])*weights[valid,k,None]
reference=np.c_[skin,np.ones(len(skin))]@world.T
reference[:,3]=1
reference=reference@proj.T
results={}
for name,source in [('local',pos),('skinned',skin),('reference_clip',reference[:,:3])]:
    fit=np.linalg.lstsq(np.c_[source,np.ones(len(source))],actual,rcond=None)
    err=np.c_[source,np.ones(len(source))]@fit[0]-actual
    results[name]=dict(mean_abs=float(abs(err).mean()),max_abs=float(abs(err).max()),matrix=fit[0].tolist())


camera=actual@np.linalg.inv(proj.T)
results['projection_inversion']=dict(w_min=float(camera[:,3].min()),w_max=float(camera[:,3].max()),w_mean=float(camera[:,3].mean()),
                                     camera_min=camera[:,:3].min(axis=0).tolist(),camera_max=camera[:,:3].max(axis=0).tolist())
model_observed=camera@np.linalg.inv(world.T)
active=sorted(set(ids[weights>0].tolist()))
design=np.zeros((len(unique),len(active)*4))
for row in range(len(unique)):
 for k in range(4):
  if weights[row,k]>0:
   start=active.index(ids[row,k])*4
   design[row,start:start+4]+=np.r_[pos[row],1]*weights[row,k]
train=np.arange(len(unique))%3!=0
fit,residual,rank,singular=np.linalg.lstsq(design[train],model_observed[train,:3],rcond=1e-8)
delta=design@fit-model_observed[:,:3]
results['recover_bones']=dict(active=len(active),columns=design.shape[1],train_rank=int(rank),
                             train_error=float(abs(delta[train]).max()),heldout_error=float(abs(delta[~train]).max()),
                             heldout_mean=float(abs(delta[~train]).mean()))

combo=[]
for stride in (56,60):
 for fmt in ('<4H','<4B'):
  for mask in (65535,255):
   for bone_shift in range(-64,65,4):
    x=[]
    for v in unique:
     v=int(v)
     point=np.array(struct.unpack_from('<3f',f[1],v*stride))
     ws=struct.unpack_from('<4B',f[0],v*stride)
     bs=struct.unpack_from(fmt,f[2],v*stride)
     out=np.zeros(3)
     for w,b in zip(ws,bs):
      at=(b&mask)*48+bone_shift
      if w and 0<=at<=len(f[5])-48:
       m=np.array(struct.unpack_from('<12f',f[5],at)).reshape(3,4)
       out+=(m@np.r_[point,1])*(w/255.)
     x.append(out)
    transformed=np.c_[x,np.ones(len(x))]@world.T
    transformed[:,3]=1
    clip=transformed@proj.T
    if np.isfinite(clip).all():
     combo.append(dict(stride=stride,fmt=fmt,mask=mask,bone_shift=bone_shift,error=float(abs(clip-actual).mean())))
results['best_joint_hypotheses']=sorted(combo,key=lambda x:x['error'])[:8]
print(json.dumps(results,indent=2))
