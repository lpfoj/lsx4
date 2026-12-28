"""An interrupted diagnostic receipt must not destroy its previous authority."""
import errno
import importlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
p = importlib.import_module('sons_primary_parity_control')


class ParityStatePublish(unittest.TestCase):
    def test_complete_successor_is_atomic_and_byte_exact(self):
        with tempfile.TemporaryDirectory(prefix='lsx4-state-publish-') as directory:
            root = Path(directory)
            old = b'{"previous":true}'
            (root/'state.json').write_bytes(old)
            value = {'next': True, 'unicode': '\u041f'}
            with mock.patch.object(p, 'ROOT', root):
                p.save(value)
                self.assertEqual(p.state(), value)
            self.assertEqual((root/'state.json').read_bytes(), json.dumps(value, indent=2).encode())
            self.assertEqual(list(root.glob('*.partial')), [])

    def test_enospc_before_replace_preserves_old_receipt_and_failed_successor(self):
        with tempfile.TemporaryDirectory(prefix='lsx4-state-publish-') as directory:
            root = Path(directory)
            old = b'{"previous":true}'
            (root/'state.json').write_bytes(old)
            with mock.patch.object(p, 'ROOT', root), mock.patch.object(p.os, 'fsync', side_effect=OSError(errno.ENOSPC, 'full')):
                with self.assertRaises(OSError):
                    p.save({'next': True})
            self.assertEqual((root/'state.json').read_bytes(), old)
            pending = list(root.glob('*.partial'))
            self.assertEqual(len(pending), 1)
            self.assertEqual(json.loads(pending[0].read_bytes()), {'next': True})


if __name__ == '__main__':
    unittest.main()
