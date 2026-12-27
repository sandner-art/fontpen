"""Render mixed-script text the way TextMeshPro's fallback chain does: each
character comes from the first font in the list that has it (no shaping).

usage: fallback_render.py OUT.png SIZE "line 1" ["line 2" ...] --fonts a.ttf,b.ttf,c.ttf
"""
import sys

import numpy as np
from fontTools.misc.transform import Transform
from fontTools.pens.freetypePen import FreeTypePen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from PIL import Image

args = sys.argv[1:]
fi = args.index("--fonts")
font_paths = args[fi + 1].split(",")
del args[fi:fi + 2]
out, size, lines = args[0], float(args[1]), args[2:]
fonts = []
for p in font_paths:
    f = TTFont(p)
    fonts.append((f, f.getBestCmap(), f.getGlyphSet(), f["head"].unitsPerEm))

rows = []
lh = int(size * 1.45)
for line in lines:
    pen = FreeTypePen(None)
    x = 0.0
    for ch in line:
        for f, cmap, gs, upem in fonts:
            if ord(ch) in cmap:
                g = gs[cmap[ord(ch)]]
                s = 1000.0 / upem
                rec = DecomposingRecordingPen(gs)
                g.draw(rec)
                rec.replay(TransformPen(pen, (s, 0, 0, s, x, 0)))
                x += g.width * s
                break
    sc = size / 1000.0
    arr = pen.array(width=int(x * sc) + 8, height=lh, transform=Transform(sc, 0, 0, sc, 4, 0.3 * lh), contain=False)
    rows.append(Image.fromarray((255 - np.clip(arr, 0, 1) * 235).astype("uint8")))
W = max(r.width for r in rows)
img = Image.new("L", (W, sum(r.height for r in rows)), 255)
y = 0
for r in rows:
    img.paste(r, (0, y))
    y += r.height
img.save(out)
print("saved", out)
