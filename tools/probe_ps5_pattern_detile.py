"""Bounded physical GPU byte proof, synthetic data only, no APK/game changes."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / 'tests'))
from tests.test_ps5_pattern_detile_execution import oracle_source
import sons_primary_parity_control as own

NATIVE = REPO / 'src/executor/ps5_desktop'
ROOT = Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-pattern-detile-proof-20261029')
TEMPLATE = Path(r'D:\LProj\PetProj\tlou-gold-vivo-20261006\vivo_fresh_gpu_byte_probe_20261021.cpp')
NDK = Path(r'C:\Users\Litesav\AppData\Local\Android\Sdk\ndk\29.0.14206865\toolchains\llvm\prebuilt\windows-x86_64\bin')


def build():
    ROOT.mkdir(exist_ok=False)
    source = TEMPLATE.read_text()
    def replace_once(old, new):
        nonlocal source
        assert source.count(old) == 1, old
        source = source.replace(old, new)
    replace_once('#include "gen5_fresh_upload.h"',
                 '#include "gen5_fresh_upload.h"\n#include "agc_video_scanout.h"\n#include "gen5_r8_microtile.h"')
    replace_once('using namespace Lsx4::Ps5Desktop;',
                 'using namespace Lsx4::Ps5Desktop;\n' + oracle_source())
    start = source.index('    const Case cases[]=')
    end = source.index(';', start) + 1
    source = source[:start] + r'''
    const Case cases[]={
      {5,132,67,1,1,1},{5,516,259,2,1,1},{5,960,540,4,1,1},
      {5,516,259,8,1,3},{5,512,512,16,1,1},{5,32,48,4,8,1},
      {5,16,16,16,8,1},{9,132,67,1,1,1},{9,516,259,2,1,1},
      {9,960,540,4,1,1},{9,516,259,8,1,3},{9,512,512,16,1,1},
      {9,32,48,4,8,1},{9,16,16,16,8,1},
      {24,960,540,1,1,1},{27,960,540,4,1,1}};
''' + source[end:]
    replace_once('c.levels>1?mip:AgcSampledMipZero{}},fresh)',
                 'c.levels>1?mip:AgcSampledMipZero{},c.mode==5||c.mode==9},fresh,&GetGen5SwizzlePattern)')
    replace_once('for(uint32_t i=0;i<linear;++i){const auto address=Gen5DetileSourceByte(p,i);if(address>=fresh.bytes)return 2;expected[i]=source[address];}', r'''
        // Independent CPU converter, not the new GPU-plan address function.
        if(c.levels>1){
            std::vector<uint8_t> original(parent);
            std::memcpy(original.data()+fresh.offset,source,fresh.bytes);
            if(!UploadAgcSampledMipZero(mip,original,expected,c.mode,c.w,c.h,c.b))return 2;
        }else for(unsigned z=0;z<c.depth;++z){
            if(!TransformGen5GuestImage(true,
                std::span<const uint8_t>(source+z*p.source_slice_bytes,p.source_slice_bytes),
                std::span<uint8_t>(expected).subspan(z*p.linear_slice_bytes,p.linear_slice_bytes),
                c.mode,c.w,c.h,c.b,true,z,false,false,false))return 2;
        }
''')
    replace_once('if(checked<14)return 2;', 'if(checked!=32||refused)return 2;')
    cpp, binary = ROOT / 'probe.cpp', ROOT / 'probe'
    cpp.write_text(source, encoding='utf-8')
    command = [str(NDK / 'aarch64-linux-android28-clang++.cmd'), '-std=c++20', '-O2',
               '-static-libstdc++', '-fPIE', '-pie', '-I' + str(NATIVE), str(cpp),
               '-lvulkan', '-o', str(binary)]
    result = subprocess.run(command, capture_output=True, timeout=90)
    (ROOT / 'build.log').write_bytes(result.stdout + result.stderr)
    result.check_returncode()
    receipt = dict(template=str(TEMPLATE), templateSha256=hashlib.sha256(TEMPLATE.read_bytes()).hexdigest(),
                   sourceSha256=hashlib.sha256(cpp.read_bytes()).hexdigest(),
                   binarySha256=hashlib.sha256(binary.read_bytes()).hexdigest(),
                   sourceContract='Existing CPU converter versus unchanged flat/row GPU kernels',
                   syntheticOnly=True, gameIo=False, settingsChanged=False, apkInstalled=False)
    (ROOT / 'build-receipt.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
    print('Built synthetic physical byte probe:', ROOT)


def run():
    own.idle()
    own.D.physical()
    receipt = json.loads((ROOT / 'build-receipt.json').read_text())
    binary = ROOT / 'probe'
    assert hashlib.sha256(binary.read_bytes()).hexdigest() == receipt['binarySha256']
    remote = '/data/local/tmp/lsx4-pattern-detile-' + receipt['binarySha256'][:16]
    assert own.D.call('shell', 'test', '-e', remote, check=False).returncode == 1
    own.D.call('push', str(binary), remote)
    assert own.D.text('shell', 'sha256sum', remote).split()[0] == receipt['binarySha256']
    own.D.call('shell', 'chmod', '700', remote)
    own.idle()

    result = subprocess.run([*own.D.base, 'shell', remote], capture_output=True, timeout=40)
    with (ROOT / 'physical-result.txt').open('xb') as output:
        output.write(result.stdout + result.stderr)
    result.check_returncode()
    assert b'RESULT PASS dispatches=32 ' in result.stdout
    own.idle()
    print(result.stdout.decode().splitlines()[-1])


if __name__ == '__main__':
    {'build': build, 'run': run}[sys.argv[1]]()
