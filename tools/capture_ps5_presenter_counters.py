"""Read only compiler-proven inline primitives; never follow a heap pointer.

Approximate asynchronous snapshots, not a mutex-consistent view of the object.
Only monotone deltas of one exact owner may be used as diagnostic evidence.
"""
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import time
import sons_primary_parity_control as p

LAYOUT = Path(r'C:/Users/Litesav/AppData/Local/Temp/lsx4-deep-parity-20261030/presenter-layout-R81v2')
ROOT = LAYOUT.parent
SAFE_NESTED = {
    'retired_graphics_descriptors.stats', 'graphics_readonly_buffers.stats',
    'tile_admission_audit',
    'graphics_sampled_shared_pins_stats', 'graphics_pipeline_bundle_stats',
    'geometry_programs.stats', 'graphics_cpu_linear_uploads.stats',
    'queued_depth_binding_stats', 'queued_color_input_stats', 'queued_output_stats',
    'protected_output_stats', 'canonical_image_stats',

    'retired_buffers', 'retired_compute_buffers', 'retired_graphics_images',
    'program_uploads.stats',
    'device_samplers.stats',
    'graphics_descriptor_arena.stats',
    'retired_secondary_commands.stats', 'retired_graphics_commands.stats', 'retired_tile_wrappers.stats',
}
TYPES = {'std::uint64_t': 8, 'std::uint32_t': 4, 'std::size_t': 8, '_Bool': 1}


def parse_layout(text):
    records = text.split('*** Dumping AST Record Layout')
    records = [r for r in records if re.search(r'^\s*0 \| struct Lsx4::Ps5Desktop::\(anonymous namespace\)::Presenter\s*$', r, re.M)]
    assert len(records) == 1
    record = records[0]
    size = int(re.search(r'\[sizeof=(\d+),', record)[1])
    parents = {}
    fields = {}
    for line in record.splitlines()[1:]:
        match = re.match(r'^\s*(\d+) \|( +)(.+)$', line)
        if not match:
            continue
        offset, spaces, declaration = match.groups()
        depth = len(spaces)
        if depth == 1:
            continue

        for key in list(parents):
            if key >= depth:
                del parents[key]
        name = declaration.rsplit(' ', 1)[-1]
        if not re.fullmatch(r'[A-Za-z_]\w*', name):
            continue
        path = '.'.join([parents[k] for k in sorted(parents)] + [name])
        parents[depth] = name
        primitive = declaration.rsplit(' ', 1)[0]
        if primitive not in TYPES:
            continue
        if depth != 3 and path.rsplit('.', 1)[0] not in SAFE_NESTED:
            continue
        offset, width = int(offset), TYPES[primitive]
        assert offset >= 0 and offset + width <= size and (width == 1 or offset % width == 0)
        assert path not in fields
        fields[path] = dict(offset=offset, bytes=width, type=primitive)
    required = {'tile_batch_groups', 'tile_batch_draws', 'queued_pressure_waits',
                'graphics_pipeline_bundle_stats.pipeline_create_calls', 'queued_output_stats.fallbacks'}
    assert required <= fields.keys(), required - fields.keys()
    return size, fields


def read(label, selection=None, include_present=False):
    assert label.isalnum()
    owner, maps = p.owned()
    receipt = json.loads((LAYOUT / 'receipt.json').read_text())
    text = (LAYOUT / 'layouts.txt').read_text()
    assert hashlib.sha256(text.encode()).hexdigest() == receipt['layoutSha256']
    linked = Path(owner['nativeUpdate']['source']) / 'liblsx4_executor_ps5_android.so.linked'
    raw = linked.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == receipt['candidateVerification']['linkedSha256']
    assert owner['primaryCore'] == receipt['candidateVerification']['ps5']
    assert raw[:6] == b'\x7fELF\x02\x01' and struct.unpack_from('<H', raw, 16)[0] == 3
    phoff = struct.unpack_from('<Q', raw, 32)[0]
    step, count = struct.unpack_from('<HH', raw, 54)
    loads = [struct.unpack_from('<IIQQQQQQ', raw, phoff+i*step) for i in range(count)
             if struct.unpack_from('<I', raw, phoff+i*step)[0] == 1]
    assert min(v[2] for v in loads) == min(v[3] for v in loads) == 0
    nm = Path(r'C:/Users/Litesav/AppData/Local/Android/Sdk/ndk/29.0.14206865/toolchains/llvm/prebuilt/windows-x86_64/bin/llvm-nm.exe')
    symbols = subprocess.check_output([str(nm), '-anCS', str(linked)], text=True)
    found = re.findall(r'^([0-9a-f]+) ([0-9a-f]+) [bBdD] Lsx4::Ps5Desktop::\(anonymous namespace\)::g_presenter$', symbols, re.M)
    assert len(found) == 1, found
    symbol, actual_size = [int(n, 16) for n in found[0]]
    size, fields = parse_layout(text)
    assert actual_size == size, (actual_size, size)
    if selection is not None:
        assert isinstance(selection,set) and selection and len(selection)<=24 and selection<=fields.keys()
        fields={name:value for name,value in fields.items() if name in selection}
    rows = [r.split() for r in maps.splitlines()]
    bases = [int(r[0].split('-')[0], 16) for r in rows if p.RUNTIME in r[-1] and
             r[4] == owner['inode'] and int(r[2], 16) == 0]
    assert len(bases) == 1
    address = bases[0] + symbol
    present_address=None
    if include_present:
        matches=re.findall(r'^([0-9a-f]+) ([0-9a-f]+) [bBdD] Lsx4::Ps5Desktop::\(anonymous namespace\)::g_present_count$',symbols,re.M)
        assert len(matches)==1 and int(matches[0][1],16)==8
        present_address=bases[0]+int(matches[0][0],16)
        assert present_address%8==0 and any(r[1].startswith('r') and int(r[0].split('-')[0],16)<=present_address and present_address+8<=int(r[0].split('-')[1],16) for r in rows)


    commands = []
    if include_present:commands.append('dd if=/proc/%d/mem bs=8 skip=%d count=1 status=none' % (owner['pid'],present_address//8))
    for value in fields.values():
        at = address + value['offset']
        assert any(r[1].startswith('r') and int(r[0].split('-')[0], 16) <= at and
                   at + value['bytes'] <= int(r[0].split('-')[1], 16) for r in rows)
        commands.append('dd if=/proc/%d/mem bs=1 skip=%d count=%d status=none' % (owner['pid'], at, value['bytes']))
    if include_present:commands.append('dd if=/proc/%d/mem bs=8 skip=%d count=1 status=none' % (owner['pid'],present_address//8))
    started = time.monotonic()


    result = p.D.call('exec-out', 'run-as', 'app.lsx4.android', 'sh', '-c', ' && '.join(commands), check=False)
    assert result.returncode == 0, result.stderr.decode(errors='replace')
    assert len(result.stdout) == sum(v['bytes'] for v in fields.values())+(16 if include_present else 0), (len(result.stdout), result.stdout[:80])
    values, cursor = {}, 8 if include_present else 0
    for name, field in fields.items():
        end = cursor + field['bytes']
        values[name] = int.from_bytes(result.stdout[cursor:end], 'little')
        cursor = end
    current, _ = p.owned()
    assert (current['pid'], current['start']) == (owner['pid'], owner['start'])
    report = dict(pid=owner['pid'], start=owner['start'], core=owner['primaryCore'],
        hostMonotonicStart=started, readDurationSeconds=time.monotonic()-started,
        asynchronousSnapshot=True, noPointersFollowed=True, noPause=True,
        layoutReceipt=receipt, fields=fields, values=values)
    if include_present:
        report['presentCounterBracket']=dict(before=int.from_bytes(result.stdout[:8],'little'),
            after=int.from_bytes(result.stdout[-8:],'little'),exactSymbolBytes=8,globalName='g_present_count',asynchronous=True)
        assert report['presentCounterBracket']['after']>=report['presentCounterBracket']['before']
    with (ROOT / ('presenter-'+label+'.json')).open('x') as stream:
        json.dump(report, stream, indent=2)
    print(json.dumps(dict(path=str(ROOT / ('presenter-'+label+'.json')), fields=len(fields),
        readSeconds=report['readDurationSeconds'])), flush=True)
    return report


if __name__ == '__main__':
    import sys
    if sys.argv[1:] == ['--validate-layout']:
        size, fields = parse_layout((LAYOUT / 'layouts.txt').read_text())
        print(json.dumps(dict(size=size, fields=len(fields), names=list(fields))))
    else:
        read(sys.argv[1])
