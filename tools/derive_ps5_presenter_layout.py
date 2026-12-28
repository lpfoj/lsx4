"""Compile-only Android ABI layout from frozen R81 inputs, never linked/loaded."""
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / 'build/android-arm64-ps5both'
CANDIDATE = Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-sons-r81-20261028')
OUT = Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030/presenter-layout-R81v2')


def main():
    OUT.mkdir(exist_ok=False)
    frozen = json.loads((CANDIDATE / 'source-inputs-after.json').read_text())
    for name, expected in frozen.items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == expected, name
    ninja = (CANDIDATE / 'candidate.ninja').read_text()
    block = re.search(r'^build [^\n]*?/vulkan_presenter\.ps5\.o:.*?(?=\n\n)', ninja, re.M | re.S)
    assert block
    values = dict(re.findall(r'^  (DEFINES|FLAGS|INCLUDES) = (.*)$', block[0], re.M))
    assert set(values) == {'DEFINES', 'FLAGS', 'INCLUDES'}
    rules = (BUILD / 'CMakeFiles/rules.ninja').read_text()
    rule = re.search(r'^rule CXX_COMPILER__lsx4_executor_ps5_android_unscanned_Release\n.*?(?=\n\n)', rules, re.M | re.S)[0]
    prefix = re.search(r'\$\{CODE_CHECK\}([^\n]+?) \$DEFINES', rule)[1]

    command = prefix.split() + shlex.split(values['DEFINES']) + shlex.split(values['INCLUDES']) + shlex.split(values['FLAGS'])
    assert Path(command[0]).name == 'clang++.exe'
    assert '--target=aarch64-none-linux-android26' in command
    command += ['-fsyntax-only', '-Xclang', '-fdump-record-layouts', str(ROOT / 'src/executor/ps5_desktop/vulkan_presenter.cpp')]
    (OUT / 'command.json').write_text(json.dumps(command, indent=2))
    kept = []
    current = []
    def flush():
        if any(re.search(r'\b(Presenter|Gen5SharedGraphicsSampledCache|Gen5GeometryProgramCache|Gen5SharedImageAllocationPool|Gen5GraphicsLinearUploadCache|Gen5GraphicsLinearAllocationPool|Gen5FrameResourceBudget)\b', line) for line in current[:4]):
            kept.append(''.join(current))
        current.clear()
    with (OUT / 'compiler-errors.txt').open('xb') as errors:
        process = subprocess.Popen(command, cwd=BUILD, stdout=subprocess.PIPE, stderr=errors, text=True)
        for line in process.stdout:
            if line.startswith('*** Dumping AST Record Layout'):
                flush()
            current.append(line)
        flush()
        result = process.wait(timeout=120)
    assert result == 0, 'See compiler-errors.txt; no runtime changed.'
    layout = '\n'.join(kept)
    assert re.search(r'^\s*0 \| struct .*Presenter\s*$', layout, re.M)
    (OUT / 'layouts.txt').write_text(layout)
    tag=re.fullmatch(r'lsx4-sons-(r\d+)-20261028',CANDIDATE.name)
    assert tag, 'Explicit candidate directory required'
    receipt = dict(inputs=len(frozen), candidate=tag[1].upper(), sourceSha256=frozen['src/executor/ps5_desktop/vulkan_presenter.cpp'],
        candidateVerification=json.loads((CANDIDATE / 'verification.json').read_text()),
        syntaxOnly=True, linked=False, loaded=False, compilerExit=result,
        layoutSha256=hashlib.sha256(layout.encode()).hexdigest(), records=len(kept))
    (OUT / 'receipt.json').write_text(json.dumps(receipt, indent=2))
    print(json.dumps(dict(path=str(OUT), records=len(kept), bytes=len(layout))))


if __name__ == '__main__':
    main()
