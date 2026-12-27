"""Import drawing sheets (scans, phone photos, or images made by an image
generator from an exported template) into a .fpn design.

usage:
  sheet_import.py LAYOUT.json OUT.fpn page1.jpg [page2.png sheet.pdf ...]
                  [--style round|squarish|square] [--weight 400]
                  [--include designs/squarish_cyrillic.fpn --pen S]
                  [--no-markers] [--check OUT_check.png]

Each drawn letter becomes a skeleton (centerlines) that the engine redraws with
one pen, so the same drawing gives every weight (ExtraLight..ExtraBold) and any
pen style. The drawn stroke thickness is measured and becomes the --weight
master (default Regular); --style picks the pen (round marker ends, Gemunu-like
squarish corners, or sharp). With --include, the drawn glyphs are added to (or
replace glyphs in) an existing design and drawn with its pen.

Then:  python tools/build.py OUT.fpn build_dir --family "My Font"
"""
import argparse
import os
import sys
import unicodedata

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np
from fontTools.agl import UV2AGL
from PIL import Image, ImageOps
from scipy import ndimage

from fontpen.sheet import Layout, read_code, rectify
from fontpen.skeleton import Raster, stroke_widths, trace

WEIGHT_RATIO = {200: 0.568, 400: 1.0, 800: 1.827}    # stem ratios of the reference family
PENS = {
    "round": "rx=wx/2 ry=wy/2 ri=wx*0.2 k=0.552",
    "squarish": "rx=20+0.6*wx ry=20+0.6*wy ri=3 k=0.70",
    "square": "rx=0 ry=0 ri=0 k=0.70",
}


def ratio(w):
    ks = sorted(WEIGHT_RATIO)
    if w <= ks[0]:
        return WEIGHT_RATIO[ks[0]]
    for a, b in zip(ks, ks[1:]):
        if w <= b:
            t = (w - a) / (b - a)
            return WEIGHT_RATIO[a] + t * (WEIGHT_RATIO[b] - WEIGHT_RATIO[a])
    return WEIGHT_RATIO[ks[-1]]


def load_images(paths):
    for p in paths:
        if p.lower().endswith(".pdf"):
            import pypdfium2 as pdfium
            pdf = pdfium.PdfDocument(p)
            for i in range(len(pdf)):
                yield f"{os.path.basename(p)}#{i + 1}", pdf[i].render(scale=300 / 72).to_pil()
        else:
            yield os.path.basename(p), ImageOps.exif_transpose(Image.open(p))


def cell_ink(page, layout, i, up=2, inset=5):
    """-> (binary ink image, Raster) for cell i of a rectified page."""
    _, box = layout.cell(i)
    s = layout.grid()["s"]
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    crop = page[y0 + inset:y1 - inset, x0 + inset:x1 - inset]
    big = ndimage.zoom(crop, up, order=1)
    ink = big < 0.5
    lab, n = ndimage.label(ink, structure=np.ones((3, 3)))
    if n:
        sizes = ndimage.sum(ink, lab, range(1, n + 1))
        keep = np.zeros(n + 1, bool)
        keep[1:] = sizes >= 30 * up * up
        ink = keep[lab]
    # close 1-px gaps in the ink without filling counters
    ink = ink | (ndimage.binary_closing(ink, iterations=1) & ndimage.binary_fill_holes(ink))
    ux0 = layout.ux[0] + (x0 + inset - box[0]) / s
    ytop = layout.uy[1] - (y0 + inset - box[1]) / s
    ybottom = ytop - crop.shape[0] / s
    return ink, Raster(up * s, ux0, ybottom, ink.shape[0])


def side_class(ink, raster, w0, side, ytop):
    """'s' straight, 'r' round, 'd' diagonal/open: how much of the body height
    has ink close to the glyph's outermost edge on that side."""
    cols = np.nonzero(ink.any(axis=0))[0]
    if len(cols) == 0:
        return "r"
    edge = cols[0] if side == "l" else cols[-1]
    rows = []
    for r in range(ink.shape[0]):
        y = (ink.shape[0] - 1 - r + 0.5) / raster.px + raster.y0
        if 0 <= y <= ytop:
            xs = np.nonzero(ink[r])[0]
            if len(xs):
                rows.append(abs((xs[0] if side == "l" else xs[-1]) - edge) / raster.px)
    if not rows:
        return "r"
    near = np.mean(np.array(rows) < 0.6 * w0)
    return "s" if near > 0.65 else ("r" if near > 0.28 else "d")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("layout")
    ap.add_argument("out")
    ap.add_argument("images", nargs="+")
    ap.add_argument("--style", choices=list(PENS), default="round")
    ap.add_argument("--weight", type=float, default=400, help="weight the drawing represents")
    ap.add_argument("--corners", choices=["keep", "square"], default="keep",
                    help="keep curves as drawn, or square them (geometric / squarish drawings)")
    ap.add_argument("--include", help="add the glyphs to this design (uses its masters and pens)")
    ap.add_argument("--pen", default="D", help="pen name (with --include: one of that design's pens)")
    ap.add_argument("--no-markers", action="store_true", help="images are exact page renders, no markers needed")
    ap.add_argument("--eps", type=float, default=9.0, help="simplification tolerance in units")
    ap.add_argument("--check", help="write an overlay image: drawn ink vs the redrawn glyph")
    a = ap.parse_args()

    layout = Layout.from_json(a.layout)
    m = layout.metrics
    cap, xh = m["cap"], m["xh"]
    P = a.pen
    roundcaps = a.style == "round" and not a.include

    # ---- 1. read every cell of every page
    cells = {}
    for k, (name, img) in enumerate(load_images(a.images)):
        page = rectify(img, layout, use_markers=not a.no_markers)
        idx = read_code(page, layout)
        if idx is None or idx >= len(layout.pages):
            idx = min(k, len(layout.pages) - 1)
            print(f"{name}: page code unreadable, assuming page {idx + 1}")
        else:
            print(f"{name}: page {idx + 1}/{len(layout.pages)}")
        for i, cp in enumerate(layout.pages[idx]):
            ink, raster = cell_ink(page, layout, i)
            if ink.sum() < 150:
                continue
            cells[cp] = (ink, raster)
    if not cells:
        sys.exit("no drawn glyphs found")

    # ---- 2. stroke thickness and contrast over the whole sheet
    allw, hw, vw = [], [], []
    for cp, (ink, raster) in cells.items():
        data, dirs = stroke_widths(ink, raster)
        if len(data) == 0:
            continue
        w = data[:, 2]
        allw.append(np.median(w))
        hw += [x for x, d in zip(w, dirs) if d == "h"]
        vw += [x for x, d in zip(w, dirs) if d == "v"]
    w0 = float(np.median(allw))
    contrast = float(np.clip(np.median(hw) / np.median(vw), 0.55, 1.2)) if len(hw) > 20 and len(vw) > 20 else 1.0
    print(f"{len(cells)} glyphs, drawn stroke {w0:.0f} units (vertical {np.median(vw) if vw else w0:.0f}, "
          f"horizontal {np.median(hw) if hw else w0:.0f}), style {a.style}")

    # ---- 3. trace and write
    tol = max(16.0, 0.35 * w0)
    all_guides = {"0": 0.0, "xh": xh, "cap": cap, "desc": m["desc"], "asc": m["asc"]}
    guides = list(all_guides.items())

    def fmt(nm, sgn):
        """guide name +- half the pen's horizontal-stroke width -> (expr, base, k)"""
        g = all_guides[nm]
        if sgn == 0:
            return nm, g, 0.0
        half = f"{P}.wy/2"
        if nm == "0":
            return (half if sgn > 0 else "-" + half), g, 0.5 * sgn
        return f"{nm}{'+' if sgn > 0 else '-'}{half}", g, 0.5 * sgn

    def yexpr(y, dy=0.0):
        """Snap y to a guide: vertical stroke ends to the line, bars to line +- half width.
        -> (expr, base, k): value = base + k * wy"""
        best = None
        if abs(dy) > 0.6:                              # a vertical-ish free end
            tip = y + np.sign(dy) * (w0 / 2 if roundcaps else 0)
            for nm, g in guides:
                if abs(tip - g) < tol and (best is None or abs(tip - g) < best[0]):
                    best = (abs(tip - g), fmt(nm, -np.sign(dy) if roundcaps else 0))
        else:
            for nm, g in guides:
                for sgn in (-1, 1):
                    t = g + sgn * w0 / 2
                    if abs(y - t) < tol and (best is None or abs(y - t) < best[0]):
                        best = (abs(y - t), fmt(nm, sgn))
        return (f"{y:.0f}", round(y), 0.0) if best is None else best[1]

    head = [f"# Imported with sheet_import.py from {', '.join(os.path.basename(i) for i in a.images)}",
            f"# {len(cells)} glyphs drawn at {w0:.0f} units stroke = weight {a.weight:g}. Each glyph is a",
            f"# skeleton redrawn with pen {P}: change the pen line or the masters to restyle all of them.", ""]
    test_pens = []
    if a.include:
        head += [f"include {os.path.relpath(a.include, os.path.dirname(os.path.abspath(a.out)))}", ""]
        from fontpen.dsl import Design
        base = Design.load(a.include)
        for mname in base.master_names():
            _, pens = base.master_ns(mname)
            test_pens.append((pens[P]["wx"], pens[P]["wy"]))
    else:
        r0 = ratio(a.weight)
        head += [f"param cap={cap:g} xh={xh:g} asc={m['asc']:g} desc={m['desc']:g}", ""]
        for name, wv in (("ExtraLight", 200), ("Regular", 400), ("ExtraBold", 800)):
            sv = w0 * ratio(wv) / r0
            head.append(f"master {name:10s} wght={wv} sv={sv:.0f} sh={sv * contrast:.0f}")
            test_pens.append((round(sv), round(sv * contrast)))
        head += ["",
                 "# spacing classes: straight / round / diagonal side, capitals and lowercase",
                 "derive SBs=80-0.099*sv SBr=70-0.099*sv SBd=18-0.08*sv sbs=62-0.11*sv sbr=55-0.099*sv sbd=12-0.06*sv",
                 f"pen {P}  wx=sv wy=sh {PENS[a.style]}", ""]
        if 0x20 not in cells:
            head += ["glyph space U+0020 w=0 lsb=0 rsb=200", ""]

    def stable(terms, closed):
        """Drop interior points that would make a segment vanish or turn back at
        another weight (a point tied to a guide moves with the pen, a free one
        does not), or that sit on a straight line - so every master gets the
        same, clean outline."""
        def pos(t, wx, wy):
            (_, xb, xk), (_, yb, yk), _ = t
            return np.array([xb + xk * wx, yb + yk * wy])
        terms = list(terms)
        changed = True
        while changed and len(terms) > (3 if closed else 2):
            changed = False
            n = len(terms)
            for i in (range(n) if closed else range(1, n - 1)):
                a, b, c = terms[i - 1], terms[i], terms[(i + 1) % n]
                d0 = [np.array(b[2]) - np.array(a[2]), np.array(c[2]) - np.array(b[2])]
                cr = d0[0][0] * d0[1][1] - d0[0][1] * d0[1][0]
                bad = abs(cr) < np.sin(np.radians(2)) * np.hypot(*d0[0]) * np.hypot(*d0[1]) and d0[0] @ d0[1] > 0
                for wx, wy in test_pens:
                    u = pos(b, wx, wy) - pos(a, wx, wy)
                    v = pos(c, wx, wy) - pos(b, wx, wy)
                    nu, nv = np.hypot(*u), np.hypot(*v)
                    if nu < 4 or nv < 4 or u @ d0[0] <= 0 or v @ d0[1] <= 0:
                        bad = True
                    elif abs(u[0] * v[1] - u[1] * v[0]) < np.sin(np.radians(2)) * nu * nv:
                        bad = True                     # straight at this weight: no corner there
                if bad:
                    del terms[i]
                    changed = True
                    break
        return terms

    joints = []

    def smooth(pts, j, closed):
        """Gentle turns are parts of curves: give them a large radius so the pen
        rounds them into a continuous curve instead of a polygon corner."""
        n = len(pts)
        if not closed and j in (0, n - 1):
            return ""
        a, b, c = pts[(j - 1) % n], pts[j], pts[(j + 1) % n]
        if any(np.hypot(*(b - np.array(q))) < 1.2 * w0 for q in joints):
            return ""                                  # a crossing, not a curve
        u, v = b - a, c - b
        nu, nv = np.hypot(*u), np.hypot(*v)
        if nu < 1e-6 or nv < 1e-6:
            return ""
        turn = np.degrees(np.arccos(np.clip(u @ v / (nu * nv), -1, 1)))
        return ":rx=900:ry=900:ri=900" if 6 < turn < 58 else ""

    lines, report = [], []
    capstr = " cap0=r cap1=r" if roundcaps else ""
    for cp in sorted(cells):
        ink, raster = cells[cp]
        # small separate blobs (dots of i, ё, й-breve parts, periods) are dots, not strokes
        lab, n = ndimage.label(ink, structure=np.ones((3, 3)))
        body_ink, dots = ink.copy(), []
        for j, sl in enumerate(ndimage.find_objects(lab), start=1):
            hgt = (sl[0].stop - sl[0].start) / raster.px
            wid = (sl[1].stop - sl[1].start) / raster.px
            if max(hgt, wid) < 1.9 * w0:
                cy, cx = ndimage.center_of_mass(lab == j)
                x = (cx + 0.5) / raster.px + raster.x0
                y = (ink.shape[0] - 1 - cy + 0.5) / raster.px + raster.y0
                dots.append((x, y, max(hgt, wid) / w0 / 2))
                body_ink[lab == j] = False
        items = []
        if body_ink.any():
            items = trace(body_ink, raster, eps=a.eps, spur=max(30.0, 0.7 * w0),
                          tip="round" if roundcaps else "butt", width=w0, square=a.corners == "square")
        items += [("blob", d) for d in dots]
        joints[:] = [d for k, d in items if k == "joint"]
        cols = np.nonzero(ink.any(axis=0))[0]
        rows = np.nonzero(ink.any(axis=1))[0]
        il = cols[0] / raster.px + raster.x0
        ir = (cols[-1] + 1) / raster.px + raster.x0
        top = (ink.shape[0] - rows[0]) / raster.px + raster.y0

        def xexpr(x):
            v = int(round(x - il - w0 / 2))
            return (f"{P}.wx/2" if v == 0 else f"{P}.wx/2{v:+d}"), v, 0.5

        cat = unicodedata.category(chr(cp))
        lower = cat == "Ll" or (cat[0] != "L" and top < (xh + cap) / 2)
        # lines a letter can snap to: capitals and figures never use the
        # x-height or ascender, lowercase never the cap height
        names = ("0", "xh", "asc", "desc") if cat == "Ll" else (
            ("0", "cap", "desc") if cat in ("Lu", "Lt", "Nd") else ("0", "xh", "cap", "desc"))
        guides[:] = [(k, all_guides[k]) for k in names]
        cls = {s: side_class(ink, raster, w0, s, xh if lower else cap) for s in "lr"}
        sb = {s: (("sb" if lower else "SB") + cls[s]) for s in "lr"}
        name = UV2AGL.get(cp, f"uni{cp:04X}")
        span = ir - il - w0
        lines.append(f"glyph {name} U+{cp:04X} w={span:.0f}+{P}.wx lsb={sb['l']} rsb={sb['r']}")
        for kind, data in items:
            if kind in ("stroke", "closed"):
                closed = kind == "closed"
                pts = np.array(data)
                terms = []
                for j, (x, y) in enumerate(pts):
                    dy = 0.0
                    if not closed and j in (0, len(pts) - 1):
                        nb = pts[1] if j == 0 else pts[-2]
                        v = np.array([x, y]) - nb
                        dy = v[1] / (np.hypot(*v) + 1e-9)
                    terms.append((xexpr(x), yexpr(y, dy), (x, y)))
                terms = stable(terms, closed)
                kept = np.array([t[2] for t in terms])
                out = [f"{tx[0]},{ty[0]}" + smooth(kept, j, closed) for j, (tx, ty, _) in enumerate(terms)]
                if closed:
                    lines.append(f"  closed {P}  " + "  ".join(out))
                else:
                    lines.append(f"  stroke {P}{capstr}  " + "  ".join(out))
            elif kind in ("dot", "joint", "blob"):
                x, y = data[:2]
                k = {"dot": 0.62, "joint": 0.46}.get(kind) or round(max(0.5, data[2]), 2)
                r = f"{P}.wx*{k}"
                c = ":c" if (kind == "joint" or a.style != "square") else ""
                X = xexpr(x)[0]
                Y = yexpr(y)[0] if kind == "joint" else f"{y:.0f}"
                Y = f"({Y})"
                lines.append(f"  fill {P}  {X}-{r},{Y}-{r}{c}  {X}+{r},{Y}-{r}{c}  {X}+{r},{Y}+{r}{c}  {X}-{r},{Y}+{r}{c}")
        lines.append("")
        report.append((cp, il, ink, raster))
    open(a.out, "w", encoding="utf-8").write("\n".join(head + lines))
    print(f"wrote {a.out}")

    # ---- 4. check: drawn ink vs the redrawn glyph at the drawn weight
    if a.check:
        from fontTools.misc.transform import Transform
        from fontTools.pens.freetypePen import FreeTypePen
        from fontpen.dsl import Design
        from fontpen.outline import draw_glyph
        d = Design.load(a.out)
        master = d.add_instance("drawn", a.weight)
        by_cp = {u: g for g in d.glyphs for u in g.unicodes}
        tiles, scores = [], []
        for cp, il, ink, raster in report:
            comp = d.compile_glyph(by_cp[cp], master)
            pen = FreeTypePen(None)
            draw_glyph(comp, pen)
            dx = il - comp["lsb"]
            arr = pen.array(width=ink.shape[1], height=ink.shape[0], contain=False,
                            transform=Transform(raster.px, 0, 0, raster.px,
                                                (dx - raster.x0) * raster.px, -raster.y0 * raster.px)) > 0.5
            inter, union = (arr & ink).sum(), (arr | ink).sum()
            scores.append((inter / max(union, 1), cp))
            rgb = np.full(ink.shape + (3,), 255, np.uint8)
            rgb[ink & ~arr] = (235, 120, 120)
            rgb[arr & ~ink] = (110, 150, 245)
            rgb[arr & ink] = (60, 60, 60)
            tiles.append(Image.fromarray(rgb).resize((ink.shape[1] // 3, ink.shape[0] // 3)))
        n = len(tiles)
        cols = 10
        tw, th = tiles[0].size
        sheet = Image.new("RGB", (cols * tw, -(-n // cols) * th), "white")
        for k, t in enumerate(tiles):
            sheet.paste(t, ((k % cols) * tw, (k // cols) * th))
        sheet.save(a.check)
        mean = np.mean([s for s, _ in scores])
        worst = sorted(scores)[:6]
        print(f"check: mean overlap {mean:.1%} (dark = both, red = drawn only, blue = redrawn only) -> {a.check}")
        print("lowest: " + "  ".join(f"{chr(c)} {s:.0%}" for s, c in worst))


if __name__ == "__main__":
    main()
