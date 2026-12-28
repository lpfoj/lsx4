import importlib.util,tempfile,unittest
from pathlib import Path
spec=importlib.util.spec_from_file_location('turnip_recipe',Path(__file__).with_name('prepare_sources.py'))
r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
class RecipeTests(unittest.TestCase):
 def test_all_patches_and_variant_manifests_bound(self):
  c,cr=r.recipe('control');f,fr=r.recipe('candidate')
  self.assertEqual(c,f);self.assertEqual(len(cr),17)
  changed=[a['path']for a,b in zip(cr,fr)if a['normalizedSha256']!=b['normalizedSha256']]
  self.assertEqual(changed,['src/compiler/nir/nir_opt_varyings.c'])
  self.assertEqual(c['classification'],'RECONSTRUCTED_D9_LINEAGE_NOT_PROVEN_EXACT_D9_SOURCE')
 def test_no_overwrite_or_wrong_archive(self):
  with tempfile.TemporaryDirectory()as td:
   td=Path(td);existing=td/'existing';existing.mkdir();sentinel=existing/'keep';sentinel.write_bytes(b'keep')
   with self.assertRaises(ValueError):r.prepare(existing,'candidate',td/'absent.tar')
   self.assertEqual(sentinel.read_bytes(),b'keep')
   archive=td/'wrong.tar';archive.write_bytes(b'not the pinned archive')
   with self.assertRaises(ValueError):r.prepare(td/'fresh','candidate',archive)
   self.assertFalse((td/'fresh').exists())
 def test_paths_cannot_escape(self):
  for p in ['../x','/x','D:/x','a\\b','a/../b','a//b']:
   with self.assertRaises(ValueError):r.safe(Path.cwd(),p)
if __name__=='__main__':unittest.main()
