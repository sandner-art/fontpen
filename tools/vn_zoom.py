"""Big proof of a few strings: python tools/vn_zoom.py OUT.png SIZE font1.ttf[,font2.ttf] "text" ["text" ...]"""
import sys
import numpy as np
from fontTools.ttLib import TTFont
from fontTools.pens.freetypePen import FreeTypePen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.misc.transform import Transform
from PIL import Image

out, size, fonts, lines = sys.argv[1], float(sys.argv[2]), sys.argv[3].split(","), sys.argv[4:]
rows = []
for fp in fonts:
    f = TTFont(fp)
    cmap, gs = f.getBestCmap(), f.getGlyphSet()
    asc, desc = f["hhea"].ascent, f["hhea"].descent
    sc = size / 1000.0
    lh = int((asc - desc + 160) * sc) + 6
    for line in lines:
        pen = FreeTypePen(None)
        x = 0.0
        for ch in line:
            if ord(ch) not in cmap:
                x += 300
                continue
            gname = cmap[ord(ch)]
            rec = DecomposingRecordingPen(gs)
            gs[gname].draw(rec)
            rec.replay(TransformPen(pen, (1, 0, 0, 1, x, 0)))
            x += gs[gname].width
        arr = pen.array(width=int(x * sc) + 10, height=lh, transform=Transform(sc, 0, 0, sc, 5, -desc * sc + 3), contain=False)
        img = Image.fromarray((255 - np.clip(arr, 0, 1) * 235).astype("uint8")).convert("RGB")
        px = img.load()
        yb = lh - 1 - int(-desc * sc + 3)
        ya = lh - 1 - int((asc - desc) * sc + 3)
        for xx in range(img.width):
            for yy, col in ((yb, (120, 170, 255)), (max(ya, 0), (255, 140, 140))):
                if px[xx, yy] == (255, 255, 255):
                    px[xx, yy] = col
        rows.append(img)
W = max(r.width for r in rows)
img = Image.new("RGB", (W, sum(r.height for r in rows)), "white")
y = 0
for r in rows:
    img.paste(r, (0, y))
    y += r.height
img.save(out)
