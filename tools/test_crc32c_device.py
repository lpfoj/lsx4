"""Compare hardware and portable checksums on Vivo without starting an app."""
from pathlib import Path
import hashlib
import json
import subprocess
from tests.test_android_crc32c_dispatch_execution import PROGRAM, ROOT

SDK=Path('C:/Users/Litesav/AppData/Local/Android/Sdk')
ADB=SDK/'platform-tools/adb.exe'
OUT=Path('C:/Users/Litesav/AppData/Local/Temp/lsx4-play-crash-fixes-20261031/crc')
SERIAL='10AG263F1B001HM'


def main():
    OUT.mkdir(exist_ok=False)
    source=OUT/'check.cpp';source.write_text(PROGRAM)
    binary=OUT/'crc-contract'
    compiler=SDK/'ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin/clang++.exe'
    subprocess.run([str(compiler),'--target=aarch64-none-linux-android26','-march=armv8-a',
                    '-moutline-atomics','-std=c++20','-O2','-UNDEBUG','-I'+str(ROOT/'funnel-arm/src'),
                    str(source),'-static-libstdc++','-o',str(binary)],check=True)
    def adb(*args):return subprocess.run([str(ADB),'-s',SERIAL,*args],capture_output=True,text=True,check=True,timeout=30)
    assert adb('shell','getprop','ro.product.model').stdout.strip()=='V2546A'
    remote='/data/local/tmp/lsx4-crc-contract-20261031'
    adb('push',str(binary),remote)
    assert adb('shell','sha256sum',remote).stdout.split()[0]==hashlib.sha256(binary.read_bytes()).hexdigest()
    adb('shell','chmod','700',remote)
    result=adb('shell','timeout 15 '+remote)
    (OUT/'device.log').write_text(result.stdout+result.stderr)
    assert 'hardware_available=1' in result.stdout and 'CRC32C PASS' in result.stdout
    (OUT/'receipt.json').write_text(json.dumps(dict(serial=SERIAL,compileIsa='armv8-a',
        hardwareAndPortableBitExact=True,unalignedOffsets=16,appChanged=False,
        headerSha256=hashlib.sha256((ROOT/'funnel-arm/src/common/crc32c_checksum.h').read_bytes()).hexdigest(),
        binarySha256=hashlib.sha256(binary.read_bytes()).hexdigest()),indent=2))
    print(result.stdout)


if __name__=='__main__':main()
