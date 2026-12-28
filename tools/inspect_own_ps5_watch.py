"""Read ONLY owned PS5 watch counters with ordinary same-UID proc access.

No root, ptrace attach, process pause, protection change or memory write. If
Android refuses the read, stop. Never weaken its security settings to inspect.
Must not run inside a performance measurement window.
"""
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import sons_primary_parity_control as p


def main(label):
    assert label.isalnum()
    owner, maps = p.owned()
    candidate = Path(owner['nativeUpdate']['source'])
    receipt = json.loads((candidate / 'verification.json').read_text())
    linked = candidate / 'liblsx4_executor_ps5_android.so.linked'
    raw = linked.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == receipt['linkedSha256']
    assert raw[:6] == b'\x7fELF\x02\x01' and struct.unpack_from('<H', raw, 16)[0] == 3
    inputs = json.loads((candidate / 'source-inputs-after.json').read_text())
    schema = inputs['src/executor/ps5_desktop/amm_immutable_page_watch.h']
    base_names = ('certified certified_bytes armed_pages invalidated_pages faults fallbacks comparisons '
                  'initial_exclusions refused_excluded refused_dirty refused_execute refused_protection refused_unmapped').split()
    region_names = ('region_requests region_hits region_skipped_bytes region_compared_bytes region_invalidations '
                    'clean_epoch_hits clean_epoch_pages').split()
    schemas = {
        'c16e0a8e1a3f8f7aada44700fef6e8a96dc05e9a0517c13e0f08eb31d71ce610': base_names + region_names,
        '29fea2f487b1df04d1b6e102dd746dc68ab98843ae1b9602f4a2cce82f721e30': base_names +
            'exclude_unknown exclude_retired exclude_gpu_output exclude_physical exclude_fex_borrow exclude_fex_stack'.split() + region_names,
    }
    assert schema in schemas, 'Unreviewed native counter layout; refuse interpretation'
    names = schemas[schema]
    size = 8 * len(names)

    phoff = struct.unpack_from('<Q', raw, 32)[0]
    phsize, count = struct.unpack_from('<HH', raw, 54)
    loads = [struct.unpack_from('<IIQQQQQQ', raw, phoff + i * phsize)
             for i in range(count) if struct.unpack_from('<I', raw, phoff + i * phsize)[0] == 1]
    assert loads and min(x[2] for x in loads) == 0 and min(x[3] for x in loads) == 0
    nm = Path(r'C:\Users\Litesav\AppData\Local\Android\Sdk\ndk\29.0.14206865\toolchains\llvm\prebuilt\windows-x86_64\bin\llvm-nm.exe')
    symbols = subprocess.check_output([str(nm), '-an', str(linked)], text=True)
    found = re.findall(r'^([0-9a-f]+) [bd] _ZN12_GLOBAL__N_121g_ps5_immutable_pagesE$', symbols, re.M)
    assert len(found) == 1
    rows = [line.split() for line in maps.splitlines()
            if p.RUNTIME in line and line.split()[4] == owner['inode']]
    origins = [int(row[0].split('-')[0], 16) for row in rows if int(row[2], 16) == 0]
    assert len(origins) == 1
    address = origins[0] + int(found[0], 16)
    assert any(int(row[0].split('-')[0], 16) <= address and
               address + size <= int(row[0].split('-')[1], 16) and row[1][0] == 'r'
               for row in rows)


    result = p.D.call('exec-out', 'run-as', 'app.lsx4.android', 'dd',
                      'if=/proc/' + str(owner['pid']) + '/mem', 'bs=1',
                      'skip=' + str(address), 'count=' + str(size), 'status=none', check=False)
    record = dict(pid=owner['pid'], start=owner['start'], core=owner['primaryCore'],
                  method='ordinary-same-uid-proc-read-only', requestedBytes=size, schema=schema,
                  noPause=True, noWrites=True, exit=result.returncode)
    record['receivedBytes'] = len(result.stdout)
    if result.returncode != 0 or len(result.stdout) != size:
        record['accepted'] = False
        record['reason'] = result.stderr.decode(errors='replace')[-1000:]
    else:
        record['accepted'] = True
        record['counters'] = dict(zip(names, struct.unpack('<' + str(len(names)) + 'Q', result.stdout)))


    current, _ = p.owned()
    assert (current['pid'], current['start']) == (owner['pid'], owner['start'])
    with (p.ROOT / ('watch-' + label + '.json')).open('x', encoding='utf-8') as output:
        json.dump(record, output, indent=2)
    print(json.dumps(record))


if __name__ == '__main__':
    main(sys.argv[1])
