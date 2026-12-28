from pathlib import Path
import json
import hashlib
import shutil
import struct
import os
import tempfile
import unittest
from tools import verify_android_native_candidate as proof
from tools.android_native_media_profile import PROFILE_NAME, ARCHIVES, capture_reference


def _media_elf(codecs, tag, unused=()):
    names=sorted(set(codecs));strings=bytearray(b'\0');offsets={}
    for name in names+list(unused):
        if name not in offsets:offsets[name]=len(strings);strings.extend(name.encode()+b'\0')
    symbols=bytearray(24)
    for name in names:symbols.extend(struct.pack('<IBBHQQ',offsets[name],0x11,0,1,0,16))
    identity=hashlib.sha256((tag+','.join(names)).encode()).digest()[:20]
    note=struct.pack('<III',4,20,3)+b'GNU\0'+identity
    str_at=64;sym_at=str_at+len(strings);note_at=sym_at+len(symbols)
    payload=bytes(strings)+bytes(symbols)+note
    padding=(-len(payload))%8;section_at=64+len(payload)+padding
    ident=b'\x7fELF\x02\x01\x01'+bytes(9)
    header=struct.pack('<16sHHIQQQIHHHHHH',ident,3,183,1,0,0,section_at,0,64,0,0,64,4,0)
    sections=[(0,0,0,0,0,0,0,0,0,0),(0,3,0,0,str_at,len(strings),0,0,1,0),
              (0,2,0,0,sym_at,len(symbols),1,1,8,24),(0,7,0,0,note_at,len(note),0,0,4,0)]
    return header+payload+bytes(padding)+b''.join(struct.pack('<IIQQQQIIQQ',*s) for s in sections)


class NativeCandidateProof(unittest.TestCase):
    def test_missing_canonical_output_stays_distinct_from_a_new_artifact(self):
        from tools.build_android_crash_candidate import artifact_hash
        with tempfile.TemporaryDirectory(prefix='lsx4-canonical-') as directory:
            artifact = Path(directory) / 'absent.so'
            self.assertIsNone(artifact_hash(artifact))
            artifact.write_bytes(b'new output must not masquerade as absent')
            self.assertEqual(artifact_hash(artifact), proof.sha(artifact))

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='lsx4-native-proof-')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / 'src').mkdir()
        (self.root / 'CMakeLists.txt').write_text('fixture', encoding='utf-8')
        self.source = self.root / 'src/runtime.cpp'
        self.source.write_text('native source including uncommitted changes', encoding='utf-8')
        from tools.check_ps5_resident_build_profile import ROOT, expected
        (self.root / 'cmake').mkdir()
        (self.root / 'cmake/PS5ResidentParity.cmake').write_bytes((ROOT / 'cmake/PS5ResidentParity.cmake').read_bytes())
        self.deps=self.root/'media-dependency'
        (self.deps/'lib').mkdir(parents=True);(self.deps/'include/libavcodec').mkdir(parents=True)
        for name in ARCHIVES:(self.deps/'lib'/('lib'+name+'.a')).write_bytes(('accepted '+name).encode())
        (self.deps/'include/libavcodec/avcodec.h').write_text('accepted media header')
        self.directory = self.root / 'proof';self.directory.mkdir()
        recipe = '\n\n'.join('build CMakeFiles/lsx4_executor_ps5_android.dir/src/executor/ps5_desktop/'
                + name + '.cpp.o: CXX_COMPILER__lsx4_executor_ps5_android_Release src/' + name
                + '.cpp\n  DEFINES = ' + ' '.join('-D' + flag for flag in sorted(flags))
                + '\n  FLAGS = -O3 -g0\n' for name, flags in expected().items())
        (self.directory / 'android-arm64-ps5both.ninja').write_text(recipe, encoding='utf-8')
        frozen=proof.inputs(self.root)
        (self.directory/'source-before.json').write_text(json.dumps(frozen))
        for build,name in proof.TARGETS:
            target=name.removeprefix('lib').removesuffix('.so');path=self.directory/(build+'.ninja')
            previous=path.read_text() if path.exists() else ''
            path.write_text(previous+'\n\nbuild CMakeFiles/'+target+'.dir/src/media.cpp.o: CXX_COMPILER__'+target+'_Release src/media.cpp\n'
                '  INCLUDES = -I"'+self.deps.as_posix()+'/include"\n\n'
                'build '+name+': CXX_SHARED_LIBRARY_LINKER__'+target+'_Release fixture.o\n'
                '  LINK_FLAGS = -static-libstdc++ -Wl,--gc-sections\n'
                '  LINK_LIBRARIES = "'+self.deps.as_posix()+'/lib/libavcodec.a"\n\n')
            data=_media_elf(['ff_h264_decoder','ff_bink_decoder','ff_aac_decoder'],name)
            artifact=self.directory/name;artifact.write_bytes(data)
            symbols=self.directory/(name+'.symbols');symbols.write_bytes(data)
            (self.directory/(build+'-verification.json')).write_text(json.dumps(dict(
                artifact=str(artifact),sourceFreeze=True,originalUnchanged=True,sourceFiles=len(frozen),
                sha256=proof.sha(artifact),symbolsPath=str(symbols),symbolsSha256=proof.sha(symbols))))
        reference=self.root/'reference';reference.mkdir()
        for build,name in proof.TARGETS:
            for filename in (build+'.ninja',name,name+'.symbols'):shutil.copyfile(self.directory/filename,reference/filename)
        (self.directory/PROFILE_NAME).write_text(json.dumps(capture_reference(reference)))

    def replace_media_candidate(self, codecs, unused=()):
        build,name=proof.TARGETS[0];artifact=self.directory/name;symbols=self.directory/(name+'.symbols')
        data=_media_elf(codecs,name,unused);artifact.write_bytes(data);symbols.write_bytes(data)
        path=self.directory/(build+'-verification.json');receipt=json.loads(path.read_text())
        receipt['sha256']=proof.sha(artifact);receipt['symbolsSha256']=proof.sha(symbols);path.write_text(json.dumps(receipt))

    def test_matching_dirty_native_sources_and_both_artifacts(self):
        self.assertEqual(len(proof.verify(self.directory, self.root)), 2)

    def test_newer_library_timestamp_does_not_hide_source_changes(self):
        self.source.write_text('Claude edited native source', encoding='utf-8')
        for _, name in proof.TARGETS:
            os.utime(self.directory / name, (2147483647, 2147483647))
        with self.assertRaisesRegex(RuntimeError, 'Native sources changed'):
            proof.verify(self.directory, self.root)

    def test_new_untracked_header_is_also_an_input(self):
        (self.root / 'src/new.h').write_text('new native input', encoding='utf-8')
        with self.assertRaisesRegex(RuntimeError, 'new.h'):
            proof.verify(self.directory, self.root)

    def test_replaced_core_or_mixed_receipt_is_refused(self):
        artifact = self.directory / proof.TARGETS[1][1]
        artifact.write_bytes(b'old core with a new timestamp')
        with self.assertRaisesRegex(RuntimeError, 'artifact does not match'):
            proof.verify(self.directory, self.root)

    def test_matching_sources_cannot_hide_an_unoptimized_ps5_recipe(self):
        recipe = self.directory / 'android-arm64-ps5both.ninja'
        recipe.write_text(recipe.read_text().replace('-DLSX4_PS5_COMPLETE_COMMAND_REUSE=1', ''))
        with self.assertRaisesRegex(ValueError, 'profile missing'):
            proof.verify(self.directory, self.root)


    def test_changed_cxx_runtime_linkage_is_rejected_for_each_core(self):
        for build, _ in proof.TARGETS:
            recipe = self.directory / (build + '.ninja')
            original = recipe.read_text()
            try:
                recipe.write_text(original.replace('-static-libstdc++', ''))
                with self.subTest(core=build), self.assertRaisesRegex(RuntimeError, 'C[+][+] runtime linkage'):
                    proof.verify(self.directory, self.root)
            finally:
                recipe.write_text(original)

    def test_missing_core_link_recipe_is_rejected(self):
        recipe = self.directory / 'android-arm64-release.ninja'
        recipe.write_text('build unrelated.so: CXX_SHARED_LIBRARY_LINKER__unrelated_Release x.o\n'
                          '  LINK_FLAGS = -static-libstdc++\n')
        with self.assertRaisesRegex(RuntimeError, 'C[+][+] runtime linkage'):
            proof.verify(self.directory, self.root)



    def test_previously_supported_decoder_cannot_disappear(self):
        self.replace_media_candidate(['ff_h264_decoder','ff_aac_decoder'])
        with self.assertRaisesRegex(RuntimeError,'Previously supported media codecs missing'):
            proof.verify(self.directory,self.root)

    def test_codec_name_in_string_table_without_descriptor_cannot_hide_regression(self):
        self.replace_media_candidate(['ff_h264_decoder','ff_aac_decoder'],['ff_bink_decoder'])
        with self.assertRaisesRegex(RuntimeError,'Previously supported media codecs missing'):
            proof.verify(self.directory,self.root)

    def test_changed_prebuilt_media_archive_is_rejected(self):
        (self.deps/'lib/libavcodec.a').write_bytes(b'different prebuilt library')
        with self.assertRaisesRegex(RuntimeError,'media dependency changed'):
            proof.verify(self.directory,self.root)

    def test_missing_accepted_media_profile_is_rejected(self):
        (self.directory/PROFILE_NAME).unlink()
        with self.assertRaisesRegex(RuntimeError,'media profile missing'):
            proof.verify(self.directory,self.root)


if __name__ == '__main__':
    unittest.main()
