"""Restore a new pinned Mesa source tree; default operation only verifies it."""
import argparse,hashlib,json,subprocess,tarfile
from pathlib import Path,PurePosixPath
HERE=Path(__file__).resolve().parent
def sha(data):return hashlib.sha256(data).hexdigest()
def filehash(path):
 h=hashlib.sha256()
 with path.open('rb')as stream:
  for chunk in iter(lambda:stream.read(8<<20),b''):h.update(chunk)
 return h.hexdigest()
def norm(data):return data.replace(b'\r\n',b'\n')
def safe(root,relative):
 rel=PurePosixPath(relative)
 if rel.is_absolute()or ':'in relative or '\\'in relative or any(p in ('','.','..')for p in relative.split('/')):raise ValueError('Unsafe recipe path')
 result=root.joinpath(*rel.parts)
 if not result.resolve().is_relative_to(root.resolve()):raise ValueError('Recipe path escapes source')
 return result
def recipe(variant):
 m=json.loads((HERE/'manifest.json').read_text())
 v=m['variants'][variant];rows_path=safe(HERE,v['sources'])
 if filehash(rows_path)!=v['sourcesManifestSha256']:raise ValueError('Source manifest changed')
 for step in m['orderedPatches']:
  data=safe(HERE,step['path']).read_bytes()
  if sha(data)!=step['sha256']or sha(norm(data))!=step['normalizedSha256']:raise ValueError('Patch changed')
 return m,json.loads(rows_path.read_text())
def verify(root,variant):
 m,rows=recipe(variant)
 if root.is_symlink()or root.is_junction():raise ValueError('Source root redirects')
 for row in rows:
  path=safe(root,row['path'])
  if path.is_symlink()or not path.is_file()or sha(norm(path.read_bytes()))!=row['normalizedSha256']:raise ValueError('Source mismatch: '+row['path'])
 closure_path=HERE/m['sourceClosure']['path']
 if filehash(closure_path)!=m['sourceClosure']['sha256']:raise ValueError('Closure manifest changed')
 closure=json.loads(closure_path.read_text())


 expected=json.loads((HERE/'canonical-source-closure.json').read_text())
 if filehash(HERE/'canonical-source-closure.json')!=m['sourceClosure']['canonicalSha256']:raise ValueError('Canonical closure changed')
 overrides={r['path']:r['normalizedSha256']for r in rows}
 for rel,expected_sha in expected.items():
  if sha(norm(safe(root,rel).read_bytes()))!=overrides.get(rel,expected_sha):raise ValueError('Compiled closure differs: '+rel)
 receipt_path=root/'.lsx4-source-receipt.json'
 if receipt_path.exists():
  receipt=json.loads(receipt_path.read_text())
  if receipt['variant']!=variant or receipt['recipeSha256']!=filehash(HERE/'manifest.json'):raise ValueError('Prepared source receipt differs')
 return dict(variant=variant,recipeSha256=filehash(HERE/'manifest.json'),changedSourceFiles=len(rows),compiledSourceFiles=len(closure),sourceRoot=str(root.resolve()))
def prepare(root,variant,archive):
 if root.exists()or root.is_symlink():raise ValueError('Preparation requires a nonexistent output directory')
 m,_=recipe(variant)
 if filehash(archive)!=m['upstream']['archiveSha256']:raise ValueError('Upstream archive hash differs')
 with tarfile.open(archive)as tar:
  if tar.pax_headers.get('comment')!=m['upstream']['commit']:raise ValueError('Archive does not name pinned commit')
  for member in tar.getmembers():safe(root,member.name.rstrip('/'))
  root.mkdir(parents=True,exist_ok=False)
  tar.extractall(root,filter='data')
 for step in m['orderedPatches']:
  if step['variant']not in ('both',variant):continue
  data=norm(safe(HERE,step['path']).read_bytes())
  for mode in ['--check',None]:
   args=['git','-c','core.autocrlf=false','-C',str(root),'apply','--whitespace=nowarn']+([mode]if mode else[])+['-']
   subprocess.run(args,input=data,check=True)
 result=verify(root,variant)
 (root/'.lsx4-source-receipt.json').write_text(json.dumps(result,indent=2)+'\n')
 return result
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);p.add_argument('--variant',choices=['control','candidate'],required=True);p.add_argument('--prepare',action='store_true');p.add_argument('--archive',type=Path)
 args=p.parse_args()
 if args.prepare and not args.archive:p.error('--prepare requires the exact --archive')
 result=prepare(args.output,args.variant,args.archive)if args.prepare else verify(args.output,args.variant)
 print(json.dumps(result,indent=2))
if __name__=='__main__':main()
