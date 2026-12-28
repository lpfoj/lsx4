"""Measure captured GPU clip positions and draw a standalone geometric plot.

Does not alter game images or infer a successful graphics fix from statistics.
"""
import argparse
import json
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('directory', type=Path)
p.add_argument('--viewport', nargs=4, type=float, default=[960, -400, 960, 400],
               metavar=('XS', 'YS', 'XO', 'YO'))
a = p.parse_args()
reports = []
for file in sorted(a.directory.glob('positions-*.bin')):
    raw = np.frombuffer(file.read_bytes(), dtype='<u4').reshape(-1, 3, 4)
    clip = raw.view('<f4').astype(np.float64)
    sentinel = np.any(raw == 0xcdcdcdcd, axis=(1, 2))
    finite = np.all(np.isfinite(clip), axis=(1, 2))
    w = clip[:, :, 3]
    good = finite & ~sentinel & np.all(np.abs(w) > 1e-8, axis=1)
    ndc = clip[good, :, :3]/w[good, :, None]
    edges = np.linalg.norm(ndc[:, :, :2]-np.roll(ndc[:, :, :2], 1, axis=1), axis=2)
    maxedge = edges.max(axis=1) if len(edges) else np.array([])
    report = dict(file=file.name, triangles=len(clip), missingTriangles=int(sentinel.sum()),
                  nonfiniteTriangles=int((~finite).sum()),
                  wRange=[float(w.min()), float(w.max())],
                  ndcMin=ndc.min(axis=(0, 1)).tolist() if len(ndc) else None,
                  ndcMax=ndc.max(axis=(0, 1)).tolist() if len(ndc) else None,
                  edgeQuantiles=np.quantile(maxedge, [0, .5, .9, .99, 1]).tolist() if len(maxedge) else [],
                  longestPrimitiveIds=np.flatnonzero(good)[np.argsort(maxedge)[-16:]].tolist())
    reports.append(report)
    canvas = Image.new('RGB', (1920, 800), '#101820')
    draw = ImageDraw.Draw(canvas)
    xs, ys, xo, yo = a.viewport
    for triangle, edge in zip(ndc, maxedge):
        points = [(float(x*xs+xo), float(y*ys+yo)) for x, y, _ in triangle]
        if all(abs(x)<1e6 and abs(y)<1e6 for x,y in points):
            draw.line(points+[points[0]], fill='#ff7048' if edge>.25 else '#69b8c6', width=1)
    draw.text((12, 12), file.name+' — GPU positions only; not the game image', fill='white')
    canvas.save(file.with_suffix('.positions.png'))
result = a.directory/'position-analysis.json'
assert not result.exists(), 'Preserve previous analysis'
result.write_text(json.dumps(dict(viewport=a.viewport, draws=reports), indent=2))
print(json.dumps(reports, indent=2))
