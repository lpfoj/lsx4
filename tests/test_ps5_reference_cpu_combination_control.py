import base64
import hashlib
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import sons_primary_parity_control as control

class ReferenceCpuCombination(unittest.TestCase):
    def test_complete_cpu_fields_are_exact_title_and_byte_restored(self):
        original=b'''<map><int name="cpu.game.PPSA28997.scheduler" value="3" />
<int name="cpu.game.PPSA28997.memory_exceptions" value="1" />
<int name="cpu.game.PPSA28997.icache_accuracy" value="0" />
<int name="cpu.game.OTHER.memory_exceptions" value="1" />
<string name="unrelated">manual-setting</string></map>'''
        profile='files/lsx4-home/runtime-config/android-cpu-tuning-v1.ini'
        raw=b'# LSX4 Android CPU tuning v1\n# title_id=PPSA28997\nscheduler=3\nmemory_exceptions=1\nicache_accuracy=0\n'
        selected=raw.replace(b'scheduler=3',b'scheduler=0').replace(b'memory_exceptions=1',b'memory_exceptions=0')
        files={profile:raw};journal={'status':'restored'}
        class Device:
            def digest(self,path):
                return hashlib.sha256(files[path]).hexdigest() if path in files else None
            def call(self,*args):
                assert args==('exec-out','run-as','app.lsx4.android','cat',profile)
                return SimpleNamespace(stdout=files[profile])
            def script(self,command,*,data):
                path=command.split(' > ')[1];assert path not in files
                files[path]=base64.b64decode(data)
            def app(self,operation,source,target):
                assert operation=='mv' and source in files
                files[target]=files.pop(source)
        with tempfile.TemporaryDirectory(prefix='lsx4-cpu-combination-') as name:
            root=Path(name);candidate=root/'candidate.xml';candidate.write_bytes(original)
            with patch.object(control,'ROOT',root),patch.object(control,'D',Device()),\
                 patch.object(control,'idle',lambda:None),patch.object(control,'state',lambda:journal),\
                 patch.object(control,'save',lambda value:None),\
                 patch.object(control,'candidate_preferences_path',lambda:candidate):
                control.select_host_scheduler(0,reference_cpu_combination=True)
                actual=candidate.read_bytes()
                self.assertEqual(actual,original.replace(b'PPSA28997.scheduler" value="3',b'PPSA28997.scheduler" value="0')
                    .replace(b'PPSA28997.memory_exceptions" value="1',b'PPSA28997.memory_exceptions" value="0'))
                self.assertEqual(files[profile],raw)
                self.assertEqual(journal['hostSchedulerControl']['selectedProfileSha256'],hashlib.sha256(selected).hexdigest())
                files[profile]=selected
                control.restore_host_scheduler(journal)
                self.assertEqual(files[profile],raw)
                self.assertEqual(candidate.read_bytes(),original)
                self.assertNotIn('hostSchedulerControl',journal)
                self.assertEqual(journal['hostSchedulerHistory'][-1]['status'],'restored')

if __name__=='__main__':unittest.main()
