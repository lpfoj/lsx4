"""No-device tests for safe PS5 sandbox deployment (no APK/security commands)."""
import contextlib
import hashlib
import importlib.util
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SCRIPT=Path(__file__).resolve().parents[2]/'tlou-gold-vivo-20261006/astro_stage_ps5_runtime.py'
spec=importlib.util.spec_from_file_location('astro_stage',SCRIPT)
stage=importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage)

class StageRuntime(unittest.TestCase):
    def run_case(self, device='10AG263F1B001HM', game=False, mapped=False, corrupt=False, old=None):
        commands=[]
        remote={}
        if old is not None:remote[stage.REMOTE]=old
        def run(args,**kwargs):
            args=args[3:];commands.append(args)
            if args[:2]==['shell','-T']:args=[args[0]]+args[2:]
            status=0;out=b''
            if args==['shell','getprop','ro.serialno']:out=device.encode()
            elif args==['shell','pidof','app.lsx4.android:game']:
                status=0 if game else 1;out=b'321' if game else b''
            elif args==['shell','pidof','app.lsx4.android']:out=b'12'
            elif args[-1]=='/proc/12/maps':out=stage.REMOTE.encode() if mapped else b'libc.so'
            elif args[:3]==['exec-out','run-as','app.lsx4.android'] and args[3]=='cat':
                status=0 if args[4] in remote else 1;out=remote.get(args[4],b'')
            elif args[3:5]==['test','-e']:status=0 if args[5] in remote else 1
            elif args[0]=='push':remote[args[2]]=Path(args[1]).read_bytes()
            elif args[:2]==['shell','sha256sum']:
                out=(hashlib.sha256(remote[args[2]]).hexdigest()+'  '+args[2]).encode()
            elif args[3:4]==['cp']:remote[args[5]]=remote[args[4]]
            elif args[3:4]==['sha256sum']:
                value='0'*64 if corrupt and args[4].endswith('.staged') else hashlib.sha256(remote[args[4]]).hexdigest()
                out=(value+'  '+args[4]).encode()
            elif args[3:5]==['mv','-f']:remote[args[6]]=remote.pop(args[5])
            return subprocess.CompletedProcess(args,status,out,b'')
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);so=root/'candidate.so'
            data=bytearray(64);data[:6]=b'\x7fELF\x02\x01';data[18:20]=(183).to_bytes(2,'little')
            so.write_bytes(data)
            with patch.object(stage,'ROOT',root),patch.object(stage.subprocess,'run',run),contextlib.redirect_stdout(io.StringIO()):
                if device!='10AG263F1B001HM' or game or mapped or corrupt:
                    with self.assertRaises((ValueError,RuntimeError)):stage.deploy(so,'wifi-vivo')
                else:
                    stage.deploy(so,'wifi-vivo')
                    self.assertEqual(remote[stage.REMOTE],data)
                    if old is not None:
                        backups=list((root/'sandbox-runtime-backups').glob('*.so'))
                        self.assertEqual(len(backups),1);self.assertEqual(backups[0].read_bytes(),old)
            self.assertFalse(any('install' in command or 'set-installer' in command for command in commands))
            if device!='10AG263F1B001HM' or game or mapped:
                self.assertFalse(any('push' in command or 'mv' in command for command in commands))
            if corrupt:self.assertFalse(any('mv' in command for command in commands))

    def test_idle_atomic_deployment_preserves_old_library(self):self.run_case(old=b'old-runtime')
    def test_absent_sandbox_is_supported(self):self.run_case()
    def test_wrong_device_is_read_only(self):self.run_case(device='poco')
    def test_running_game_is_read_only(self):self.run_case(game=True)
    def test_runtime_mapped_in_main_process_is_read_only(self):self.run_case(mapped=True)
    def test_corrupt_transfer_cannot_be_activated(self):self.run_case(corrupt=True)

if __name__=='__main__':unittest.main()
