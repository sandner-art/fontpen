"""Before/after image: text without kerning (what TextMeshPro shows for a font
whose kerning is GPOS-only) vs with kerning (the new kern table; values are
identical to the patched GPOS, so HarfBuzz is used to lay it out). Ligatures are
off, as in TextMeshPro.

usage: compare_kern.py OUT.png "text" LABEL=font.ttf [LABEL=font.ttf ...]
"""
import sys

import numpy as np
import uharfbuzz as hb
from fontTools.misc.transform import Transform
from fontTools.pens.freetypePen import FreeTypePen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

out, text, specs = sys.argv[1], sys.argv[2], sys.argv[3:]
SIZE, LH = 52, 74
label = ImageFont.load_default()


def render(path, kern, color):
    tt = TTFont(path)
    gs, order = tt.getGlyphSet(), tt.getGlyphOrder()
    font = hb.Font(hb.Face(hb.Blob.from_file_path(path)))
    buf = hb.Buffer(); buf.add_str(text); buf.guess_segment_properties()
    hb.shape(font, buf, {"kern": kern, "liga": False, "clig": False, "calt": False})
    pen = FreeTypePen(gs)
    x = 0
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        gs[order[info.codepoint]].draw(TransformPen(pen, (1, 0, 0, 1, x + pos.x_offset, 0)))
        x += pos.x_advance
    sc = SIZE / 1000.0
    arr = pen.array(width=int(x * sc) + 4, height=LH, transform=Transform(sc, 0, 0, sc, 0, 0.27 * LH), contain=False)
    rgba = np.zeros(arr.shape + (4,), np.uint8)
    rgba[..., :3] = color
    rgba[..., 3] = (np.clip(arr, 0, 1) * 255).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


rows = []
for spec in specs:
    name, path = spec.split("=", 1)
    rows.append((f"{name}: no kerning", render(path, False, (170, 60, 60))))
    rows.append((f"{name}: kern table", render(path, True, (20, 20, 20))))
W = max(im.width for _, im in rows) + 200
img = Image.new("RGB", (W, LH * len(rows) + 20), "white")
d = ImageDraw.Draw(img)
y = 10
for i, (name, im) in enumerate(rows):
    if i and i % 2 == 0:
        d.line([(0, y - 2), (W, y - 2)], fill=(215, 215, 215))
    d.text((10, y + LH // 2 - 8), name, fill=(120, 120, 120), font=label)
    img.paste(im, (190, y), im)
    y += LH
img.save(out)
print("saved", out)
