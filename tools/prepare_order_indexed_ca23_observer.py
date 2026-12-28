"""Private indexed ca23 observer; atomic stores avoid repeated-index write races."""
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(r'C:\Users\Litesav\AppData\Local\Temp\lsx4-codex-aaa-builds-20261014\order-alias-access-20261015-bb3')
source = ROOT / 'ca23-vs-oracle-1325/vertex.spvasm'
output = ROOT / 'ca23-indexed-gs-1355/indexed-vertex.spvasm'
text = source.read_text()
assert '%u32_id_1 = OpConstant %u32_id 1' in text
assert '%u32_id_0 = OpConstant %u32_id 0' in text
pattern = r'^OpStore %oracle_ptr(\d+) %oracle_value\1$'
text, count = re.subn(pattern, lambda m:
    f'%oracle_exchange{m[1]} = OpAtomicExchange %u32_id %oracle_ptr{m[1]} '
    f'%u32_id_1 %u32_id_0 %oracle_value{m[1]}', text, flags=re.M)
assert count == 16
with output.open('x') as file:
    file.write(text)
print(json.dumps(dict(source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
    output_sha256=hashlib.sha256(output.read_bytes()).hexdigest(), atomic_observer_stores=count)))
