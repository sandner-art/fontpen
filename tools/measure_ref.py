"""Measure a reference font: bounds, stems, bar thickness, sidebearings."""
import sys
from fontTools.ttLib import TTFont
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.freetypePen import FreeTypePen
import numpy as np
from PIL import Image

def glyph_bitmap(font, ch, scale=1.0, pad=50):
    gs = font.getGlyphSet()
    name = font.getBestCmap()[ord(ch)]
    pen = FreeTypePen(gs)
    gs[name].draw(pen)
    adv = gs[name].width
    # 1 unit = 1 px at scale 1
    w = int((adv + 2 * pad) * scale)
    h = int((1200) * scale)
    from fontTools.misc.transform import Transform
    t = Transform(scale, 0, 0, scale, pad * scale, 250 * scale)
    arr = pen.array(width=w, height=h, transform=t, contain=False)
    return (arr > 0.5), adv

def runs(line):
    """Return list of (start, length) of True runs."""
    out, start = [], None
    for i, v in enumerate(line):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append((start, i - start)); start = None
    if start is not None:
        out.append((start, len(line) - start))
    return out

def info(path):
    f = TTFont(path)
    gs = f.getGlyphSet(); cmap = f.getBestCmap()
    res = {}
    for ch in "HOnoEIlxdpb":
        name = cmap[ord(ch)]
        bp = BoundsPen(gs); gs[name].draw(bp)
        g = gs[name]
        xmin, ymin, xmax, ymax = bp.bounds
        res[ch] = dict(adv=g.width, lsb=xmin, rsb=g.width - xmax, bounds=(xmin, ymin, xmax, ymax))
    bm, adv = glyph_bitmap(f, "H")
    H = bm.shape[0]
    # stems of H at y=200 (font units) -> row = H-1-(250+200)
    row = H - 1 - (250 + 200)
    res["H_stems_runs@200"] = runs(bm[row])
    # crossbar: column at mid of H
    col = 50 + adv // 2
    colruns = runs(bm[:, col][::-1])
    res["H_bar_runs(col, from bottom incl 250 offset)"] = [(s - 250, l) for s, l in colruns]
    bm, adv = glyph_bitmap(f, "o")
    res["o_rows@xmid"] = [(s - 250, l) for s, l in runs(bm[:, 50 + adv // 2][::-1])]
    res["o_cols@ymid"] = [(s - 50, l) for s, l in runs(bm[H - 1 - (250 + res['o']['bounds'][3] // 2)])]
    bm, adv = glyph_bitmap(f, "n")
    res["n_cols@y100"] = [(s - 50, l) for s, l in runs(bm[H - 1 - 350])]
    return res

if __name__ == "__main__":
    for p in sys.argv[1:]:
        print("==", p)
        for k, v in info(p).items():
            print(" ", k, v)
