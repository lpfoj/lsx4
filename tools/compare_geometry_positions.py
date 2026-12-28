"""Compare retained position captures without assuming identical index order."""
import argparse
from collections import Counter
import json
import numpy as np

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('first')
p.add_argument('second')
a = p.parse_args()
x, y = [np.fromfile(path, dtype='<u4').reshape(-1, 3, 4)
        for path in (a.first, a.second)]
cx, cy = [Counter(tuple(v) for triangle in data for v in triangle) for data in (x, y)]
tx, ty = [Counter(tuple(sorted(tuple(v) for v in triangle)) for triangle in data)
          for data in (x, y)]
def oriented(triangle):
    vertices = tuple(tuple(v) for v in triangle)
    return min(vertices[i:] + vertices[:i] for i in range(3))

ox, oy = [Counter(oriented(triangle) for triangle in data) for data in (x, y)]
reverse_x = Counter(oriented(triangle[::-1]) for triangle in x)
print(json.dumps(dict(first=a.first, second=a.second,
    triangles=[len(x), len(y)], uniqueVertices=[len(cx), len(cy)],
    exactVertexMultisets=cx == cy, unorderedTriangleMultisets=tx == ty,
    orientedTriangleMultisets=ox == oy,
    reversedWindingTriangleMultisets=reverse_x == oy,
    commonOrientedTriangles=sum((ox & oy).values()),
    commonTriangles=sum((tx & ty).values()),
    commonVertices=sum((cx & cy).values())), indent=2))
