"""Measure a reference family for a skeleton design: vertical metrics, stem and
bar thickness, and per-glyph ink width / side bearings at several weights, fitted
as a + b*sv (sv = vertical stem of H). Writes JSON.

usage: measure_family.py OUT.json W1=font.ttf W2=font.ttf ... [--chars HIO...]
"""
import json
import sys

import numpy as np
from fontTools.misc.transform import Transform
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.freetypePen import FreeTypePen
from fontTools.ttLib import TTFont


def raster(gs, name, scale=1.0):
    pen = FreeTypePen(gs)
    gs[name].draw(pen)
    b = BoundsPen(gs)
    gs[name].draw(b)
    x0, y0, x1, y1 = b.bounds
    W, H = int(x1 - x0 + 20), int(1300)
    arr = pen.array(width=W, height=H, transform=Transform(1, 0, 0, 1, -x0 + 10, 350), contain=False) > 0.5
    return arr[::-1], x0 - 10, -350          # row r -> y = r - 350 ; col c -> x = c + xoff


def run_at(arr, xoff, y, x):
    """horizontal ink run containing x at height y -> (x_start, x_end)"""
    row = arr[y + 350]
    c = int(round(x - xoff))
    if not row[c]:
        return None
    a = c
    while a > 0 and row[a - 1]:
        a -= 1
    b = c
    while b < len(row) - 1 and row[b + 1]:
        b += 1
    return a + xoff, b + 1 + xoff


def vrun(arr, xoff, x, y):
    col = arr[:, int(round(x - xoff))]
    r = y + 350
    if not col[r]:
        return None
    a = r
    while a > 0 and col[a - 1]:
        a -= 1
    b = r
    while b < len(col) - 1 and col[b + 1]:
        b += 1
    return a - 350, b + 1 - 350


def runs_v(arr, xoff, x):
    col = arr[:, int(round(x - xoff))]
    out, inside, start = [], False, 0
    for r, v in enumerate(col):
        if v and not inside:
            inside, start = True, r
        elif not v and inside:
            inside = False
            out.append((start - 350, r - 350))
    return out


def main():
    out = sys.argv[1]
    args = sys.argv[2:]
    chars = "HIODEFLTUonhmudqbpeilABCKMNPXacxy"
    if "--chars" in args:
        i = args.index("--chars")
        chars = args[i + 1]
        del args[i:i + 2]
    res = {"weights": {}, "glyphs": {}}
    for spec in args:
        w, path = spec.split("=", 1)
        tt = TTFont(path)
        cmap, gs = tt.getBestCmap(), tt.getGlyphSet()

        def bounds(ch):
            b = BoundsPen(gs)
            gs[cmap[ord(ch)]].draw(b)
            return b.bounds
        cap = bounds("H")[3]
        xh = bounds("x")[3]
        asc = bounds("d")[3]
        desc = bounds("p")[1]
        os_ = -bounds("O")[1]
        arr, xoff, _ = raster(gs, cmap[ord("H")])
        hb = bounds("H")
        sv_run = run_at(arr, xoff, int(cap * 0.25), hb[0] + 15)
        sv = sv_run[1] - sv_run[0]
        mid = (hb[0] + hb[2]) / 2
        bars = [r for r in runs_v(arr, xoff, mid)]
        bar = bars[0]
        sh = bar[1] - bar[0]
        m = dict(cap=cap, xh=xh, asc=asc, desc=desc, os=os_, sv=sv, sh=sh, H_bar=(bar[0] + bar[1]) / 2)
        # lowercase stem (n) and bar heights of a few letters
        arr, xoff, _ = raster(gs, cmap[ord("n")])
        nb = bounds("n")
        r = run_at(arr, xoff, int(xh * 0.3), nb[0] + 10)
        m["sv_lc"] = r[1] - r[0]
        for ch, key in (("E", "E_bar"), ("F", "F_bar"), ("A", "A_bar"), ("e", "e_bar")):
            arr, xoff, _ = raster(gs, cmap[ord(ch)])
            b = bounds(ch)
            x = b[0] + (b[2] - b[0]) * (0.5 if ch in "Ae" else 0.45)
            rs = runs_v(arr, xoff, x)
            if ch in "EF":
                rs = [q for q in rs if 50 < (q[0] + q[1]) / 2 < cap - 80]
            elif ch == "A":
                rs = [q for q in rs if (q[0] + q[1]) / 2 < cap * 0.6]
            elif ch == "e":
                rs = [q for q in rs if 60 < (q[0] + q[1]) / 2 < xh - 60]
            if rs:
                m[key] = (rs[0][0] + rs[0][1]) / 2
                m[key + "_t"] = rs[0][1] - rs[0][0]
        res["weights"][w] = m
        for ch in chars:
            if ord(ch) not in cmap:
                continue
            b = bounds(ch)
            adv = gs[cmap[ord(ch)]].width
            res["glyphs"].setdefault(ch, {})[w] = dict(W=b[2] - b[0], lsb=b[0], rsb=adv - b[2], adv=adv)
    # fits a + b*sv
    ws = list(res["weights"])
    sv = np.array([res["weights"][w]["sv"] for w in ws])
    A = np.stack([np.ones_like(sv), sv], 1)
    fits = {}
    for ch, d in res["glyphs"].items():
        f = {}
        for k in ("W", "lsb", "rsb"):
            y = np.array([d[w][k] for w in ws])
            c = np.linalg.lstsq(A, y, rcond=None)[0]
            f[k] = (round(float(c[0]), 1), round(float(c[1]), 3))
        fits[ch] = f
    res["fits"] = fits
    json.dump(res, open(out, "w"), indent=1, ensure_ascii=False)
    for w in ws:
        print(w, {k: round(v, 1) for k, v in res["weights"][w].items()})
    print("fits:", {ch: f["W"] for ch, f in list(fits.items())[:10]})


if __name__ == "__main__":
    main()
