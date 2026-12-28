import re, sys, os

root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'artifacts', 'opt-poco')
exp, legs = sys.argv[1], sys.argv[2:]
def frames(path):
    g = False; f = 0
    for line in open(path, encoding='utf-8', errors='ignore'):
        if line.startswith('layerName = '):
            g = 'SurfaceView[app.lsx4.android/app.lsx4.android.GameActivity](BLAST)' in line
        elif g and line.startswith('totalFrames = '):
            f += int(line.split('=')[1])
    return f
def stat(path):
    per = {}; tot = {'instructions:u': 0, 'cpu-cycles:u': 0}
    for line in open(path, encoding='utf-8', errors='ignore'):
        m = re.match(r'\s*(.+?)\s+(\d+)\s+(\d+)\s+([\d,]+)\s+(instructions:u|cpu-cycles:u)', line)
        if not m: continue
        name, cnt, ev = m.group(1).strip(), int(m.group(4).replace(',', '')), m.group(5)
        per.setdefault(name, {})[ev] = per.get(name, {}).get(ev, 0) + cnt
        tot[ev] += cnt
    return per, tot
def proof(d):
    import json
    try:
        b=json.load(open(os.path.join(d,'proof-before.json'),encoding='utf-8')); a=json.load(open(os.path.join(d,'proof-after.json'),encoding='utf-8'))
    except Exception: return None
    def g(o,*ks):
        for k in ks: o=o.get(k,{}) if isinstance(o,dict) else {}
        return o if isinstance(o,(int,float)) else 0
    return {'draws': g(a,'hud','counters','drawCalls')-g(b,'hud','counters','drawCalls'),
            'newPipelines': g(a,'gpuResidency','pipeline','newPipelines')-g(b,'gpuResidency','pipeline','newPipelines'),
            'irBlocks': g(a,'fex','values','compiledIrBlocks')-g(b,'fex','values','compiledIrBlocks'),
            'jit': g(a,'hud','counters','fexJitCompilations')-g(b,'hud','counters','fexJitCompilations'),
            'blocks': g(a,'hud','counters','generatedBlocks')-g(b,'hud','counters','generatedBlocks'),
            'submits': g(a,'hud','counters','submitCalls')-g(b,'hud','counters','submitCalls')}
def ctx(path):
    try: return ' '.join(open(path, encoding='utf-8', errors='ignore').read().split())[:90]
    except Exception: return ''
print(f"{'leg':8} {'frames':>6} {'GpuComm M/fr':>13} {'Game:Main M/fr':>15} {'total M/fr':>11} {'Mcyc/fr':>8}  context")
for leg in legs:
    d = os.path.join(root, f'{exp}-{leg}')
    try:
        per, tot = stat(os.path.join(d, 'stat-per-thread.txt')); fr = frames(os.path.join(d, 'sf-after-stat.txt'))
    except FileNotFoundError:
        print(f'{leg:8} (no data)'); continue
    if fr == 0: print(f'{leg:8} frames=0 (route/stat failed)'); continue
    g = per.get('shadPS4:GpuComm', {}).get('instructions:u', 0) / fr / 1e6
    m = per.get('Game:Main', {}).get('instructions:u', 0) / fr / 1e6
    print(f"{leg:8} {fr:6d} {g:13.1f} {m:15.1f} {tot['instructions:u']/fr/1e6:11.1f} {tot['cpu-cycles:u']/fr/1e6:8.1f}  {ctx(os.path.join(d,'context-before.txt'))}")
    pr = proof(d)
    if pr and pr['draws'] > 0:
        gi = per.get('shadPS4:GpuComm', {}).get('instructions:u', 0); mi = per.get('Game:Main', {}).get('instructions:u', 0)
        print(f"{'':8} draws={pr['draws']} ({pr['draws']/fr:.0f}/frame)  GpuComm {gi/pr['draws']/1e3:.1f}K insn/draw  Game:Main {mi/pr['draws']/1e3:.1f}K insn/draw  total {tot['instructions:u']/pr['draws']/1e3:.1f}K/draw  newPipelines={pr['newPipelines']}  irBlocks={pr['irBlocks']}  jit={pr['jit']}  blocks={pr['blocks']}  submits={pr['submits']}")
