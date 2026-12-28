"""Small offline contract tests for the real source restorer."""
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest import mock

spec = importlib.util.spec_from_file_location('recipe', Path(__file__).with_name('prepare_gold_fex_sources.py'))
recipe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recipe)


class SourceRecipeTests(unittest.TestCase):
    def test_paths_reject_escapes(self):
        for path in ('../x', 'a/../b', '/abs', 'D:/x', 'a\\b', '.git/config', 'a//b', './a'):
            with self.subTest(path=path), self.assertRaises(RuntimeError):
                recipe.relative_path(path)
        self.assertEqual(str(recipe.relative_path('src/example.cpp')), 'src/example.cpp')

    def test_exact_line_endings_and_tampering(self):
        for original, mode, indices in [(b'a\nb\n', 'LF', None), (b'a\r\nb\r\n', 'CRLF', None), (b'a\r\nb\nc', 'mixed', [0]), (b'\x00a\r\nb', 'binary', None)]:
            row = dict(path='a', sha256=recipe.sha(original), normalizedSha256=recipe.sha(recipe.normalized(original)), lineEndings=mode, crlfLineIndicesZeroBased=indices)
            candidate = original if mode == 'binary' else recipe.normalized(original)
            self.assertEqual(recipe.restore_endings(candidate, row), original)
            with self.assertRaises(RuntimeError):
                recipe.restore_endings(candidate+b'x', row)
        row['lineEndings'] = 'mixed'; row['crlfLineIndicesZeroBased'] = [-1]
        with self.assertRaises(RuntimeError):
            recipe.restore_endings(b'\x00a\nb', row)

    def test_no_overwrite_or_implicit_fetch(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            marker = root/'sentinel'; marker.write_bytes(b'keep')
            with self.assertRaises(RuntimeError):
                recipe.prepare(root, {}, None, True)
            self.assertEqual(marker.read_bytes(), b'keep')
            with self.assertRaises(RuntimeError):
                recipe.prepare(root/'fresh', {}, None, False)
            self.assertFalse((root/'fresh').exists())

    def test_all_packaged_patches_and_manifests_are_bound(self):
        data = recipe.load_recipe()
        self.assertEqual(set(data['trees']), {'fex', 'adapter'})
        self.assertEqual(len(data['requiredSubmodules']), 6)
        for tree in data['trees'].values():
            self.assertTrue(tree['files'])
            for step in tree['orderedPatches']:
                self.assertTrue(recipe.patch_bytes(step))
                with self.assertRaises(RuntimeError):
                    recipe.patch_bytes(dict(step, sha256='0'*64))

    def test_dependency_completion_cannot_replace_populated_trees(self):
        with tempfile.TemporaryDirectory() as td:
            target = Path(td)/'dependency'
            recipe.incomplete_git_directory(target)
            target.mkdir(); (target/'.git').mkdir()
            recipe.incomplete_git_directory(target)
            sentinel = target/'tracked.cpp'; sentinel.write_bytes(b'keep')
            with self.assertRaises(RuntimeError):
                recipe.incomplete_git_directory(target)
            self.assertEqual(sentinel.read_bytes(), b'keep')
            with self.assertRaises(RuntimeError):
                recipe.complete_dependencies(Path(td), {}, None, False)

    def test_ready_dependency_rejects_redirected_git_before_head_probe(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            target = root/'fex-source'/'External'/'ready'
            target.mkdir(parents=True)
            metadata = root/'external-metadata'; metadata.mkdir()
            (metadata/'HEAD').write_text('0123456789abcdef\n')
            (target/'.git').write_text('gitdir: '+str(metadata)+'\n')
            item = dict(path='External/ready', revision='0123456789abcdef')
            pinned = mock.Mock(returncode=0, stdout=b'0123456789abcdef\n')
            with mock.patch.object(recipe, 'verify'), mock.patch.object(recipe.subprocess, 'run', return_value=pinned) as probe:
                with self.assertRaises(RuntimeError):
                    recipe.complete_dependencies(root, {'requiredSubmodules': [item]}, root/'seed', False)
                probe.assert_not_called()
            with mock.patch.object(recipe, 'run') as git:
                with self.assertRaises(RuntimeError):
                    recipe.verify_submodule(root/'fex-source', item)
                git.assert_not_called()
            self.assertEqual((metadata/'HEAD').read_text(), '0123456789abcdef\n')


if __name__ == '__main__':
    unittest.main()
