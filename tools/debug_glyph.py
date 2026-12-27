"""Debug view of one glyph: merged ink (grey), each stroke's outline (colour),
cut polygons (black), skeleton points (dots).

usage: debug_glyph.py DESIGN.fpn GLYPH WEIGHT OUT.png [--mode static|vf]
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np
from PIL import Image, ImageDraw
from fontTools.pens.freetypePen import FreeTypePen
from fontTools.misc.transform import Transform

from fontpen.dsl import Design
from fontpen.geometry import stroke_contours
from fontpen.outline import merged_path

args = sys.argv[1:]
mode = "static"
if "--mode" in args:
    i = args.index("--mode"); mode = args[i + 1]; del args[i:i + 2]
path, gname, weight, out = args
d = Design.load(path)
m = d.add_instance("dbg", float(weight))
g = {x.name: x for x in d.glyphs}[gname]
comp = d.compile_glyph(g, m, mode=mode)
S = 0.8
Y0 = -250
W = int((comp["W"] + 200) * S)
H = int(1200 * S)
ox = 100


def to_px(p):
    return (ox * S + p[0] * S, H - (p[1] - Y0) * S)


pen = FreeTypePen(None)
merged_path(comp).draw(pen)
arr = pen.array(width=W, height=H, transform=Transform(S, 0, 0, S, ox * S, -Y0 * S), contain=False)
img = Image.fromarray((255 - arr * 70).astype("uint8")).convert("RGB")
dr = ImageDraw.Draw(img)


def flatten(c, steps=16):
    pts, cur = [c.start], c.start
    for op in c.ops:
        if op[0] == "l":
            pts.append(op[1]); cur = op[1]
        else:
            p0, c1, c2, p3 = cur, op[1], op[2], op[3]
            for i in range(1, steps + 1):
                t = i / steps; u = 1 - t
                pts.append(tuple(u ** 3 * p0[k] + 3 * u * u * t * c1[k] + 3 * u * t * t * c2[k] + t ** 3 * p3[k]
                                 for k in range(2)))
            cur = p3
    return pts


colors = [(220, 40, 40), (40, 90, 220), (30, 150, 60), (200, 120, 0), (150, 40, 180)]
for i, s in enumerate(comp["strokes"]):
    col = colors[i % len(colors)]
    for c in stroke_contours(s):
        pts = flatten(c)
        dr.line([to_px(p) for p in pts + [pts[0]]], fill=col, width=2)
    for p in s.pts:
        x, y = to_px((p.x, p.y))
        dr.ellipse([x - 3, y - 3, x + 3, y + 3], fill=col)
for poly in comp["cuts"]:
    dr.line([to_px(p) for p in poly + [poly[0]]], fill=(0, 0, 0), width=1)
img.save(out)
print("saved", out)
