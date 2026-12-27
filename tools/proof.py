"""Overlay proof: compiled skeleton glyphs vs. a reference font.

Black = both agree, red = only in reference, blue = only in the generated glyph.
Prints an overlap score (intersection / union of ink) per glyph and master.

usage: proof.py DESIGN.fpn OUT.png MASTER=ref.ttf [MASTER=ref.ttf ...] [--chars XYZ]
"""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from fontTools.ttLib import TTFont
from fontTools.pens.freetypePen import FreeTypePen
from fontTools.misc.transform import Transform

from fontpen.dsl import Design
from fontpen.outline import draw_glyph

Y0, Y1 = -250, 950          # font-unit band rendered


def render(draw_fn, adv, scale):
    pen = FreeTypePen(None)
    draw_fn(pen)
    w = max(1, int(round(adv * scale)))
    h = int(round((Y1 - Y0) * scale))
    t = Transform(scale, 0, 0, scale, 0, -Y0 * scale)
    return pen.array(width=w, height=h, transform=t, contain=False) > 0.5


def main():
    args = [a for a in sys.argv[1:]]
    chars = None
    if "--chars" in args:
        i = args.index("--chars")
        chars = args[i + 1]
        del args[i:i + 2]
    scale = 0.16
    if "--scale" in args:
        i = args.index("--scale")
        scale = float(args[i + 1])
        del args[i:i + 2]
    design_path, out_path, refs = args[0], args[1], args[2:]
    design = Design.load(design_path)
    glyphs = [g for g in design.glyphs if g.unicode and g.unicode != 0x20
              and (chars is None or chr(g.unicode) in chars)]
    if chars:
        glyphs.sort(key=lambda g: chars.index(chr(g.unicode)))
    pad = 14
    label_h = 18
    rows = []
    font = ImageFont.load_default()
    summary = {}
    for spec in refs:
        mname, rpath = spec.split("=", 1)
        ref = TTFont(rpath)
        gs = ref.getGlyphSet()
        cmap = ref.getBestCmap()
        cells, scores = [], []
        glyphs_here = [g for g in glyphs if g.unicode in cmap]
        for g in glyphs_here:
            comp = design.compile_glyph(g, mname)
            rname = cmap[g.unicode]
            adv = max(comp["advance"], gs[rname].width)
            a = render(lambda p: gs[rname].draw(p), adv, scale)
            b = render(lambda p: draw_glyph(comp, p), adv, scale)
            inter = np.logical_and(a, b).sum()
            union = np.logical_or(a, b).sum()
            iou = inter / union if union else 1.0
            scores.append(iou)
            img = np.full(a.shape + (3,), 255, np.uint8)
            img[a & ~b] = (225, 70, 70)
            img[b & ~a] = (50, 110, 230)
            img[a & b] = (30, 30, 30)
            cells.append((Image.fromarray(img), chr(g.unicode), iou))
        summary[mname] = scores
        h = cells[0][0].height + label_h
        wtot = sum(c[0].width + pad for c in cells) + pad + 90
        row = Image.new("RGB", (wtot, h), "white")
        d = ImageDraw.Draw(row)
        d.text((4, h // 2 - 6), mname, fill=(0, 0, 0), font=font)
        x = 90
        for im, ch, iou in cells:
            row.paste(im, (x, 0))
            d.text((x + 2, h - label_h + 3), f"{iou * 100:.0f}%", fill=(90, 90, 90), font=font)
            x += im.width + pad
        rows.append(row)
        print(f"{mname:12s} mean overlap {np.mean(scores) * 100:5.1f}%  "
              + " ".join(f"{chr(g.unicode)}:{s * 100:.0f}" for g, s in zip(glyphs_here, scores)))
    W = max(r.width for r in rows)
    sheet = Image.new("RGB", (W, sum(r.height for r in rows) + 10 * len(rows)), "white")
    y = 0
    for r in rows:
        sheet.paste(r, (0, y))
        y += r.height + 10
    sheet.save(out_path)


if __name__ == "__main__":
    main()
