"""Fast preview: render text straight from .fpn designs (no font build).

usage: preview.py OUT.png "text" DESIGN.fpn[@weight] [DESIGN.fpn[@weight] ...]
Missing glyphs are skipped. One row per design.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from PIL import Image, ImageDraw, ImageFont
from fontTools.pens.freetypePen import FreeTypePen
from fontTools.pens.transformPen import TransformPen
from fontTools.misc.transform import Transform

from fontpen.dsl import Design
from fontpen.outline import draw_glyph

args = sys.argv[1:]
kern = "--kern" in args
if kern:
    args.remove("--kern")
out, text, specs = args[0], args[1], args[2:]
scale = float(os.environ.get("PREVIEW_SCALE", "0.075"))
rows = []
for spec in specs:
    path, _, w = spec.partition("@")
    d = Design.load(path)
    master = d.add_instance(f"w{w or 400}", float(w or 400))
    by_char = {chr(u): g for g in d.glyphs for u in g.unicodes}
    pen = FreeTypePen(None)
    x = 0
    kerner = None
    if kern:
        from fontpen.kerning import Kerner, profiles
        ns, _ = d.master_ns(master)
        used = {by_char[c].name for c in text if c in by_char}
        kerner = Kerner(profiles(d, master, used), ns["cap"], ns["xh"], sv=ns["sv"])
    prev = None
    for ch in text:
        g = by_char.get(ch)
        if g is None:
            prev = None
            continue
        if kerner and prev is not None and g.unicodes and g.unicodes[0] != 0x20:
            x += kerner.pair(prev, g.name)
        comp = d.compile_glyph(g, master)
        draw_glyph(comp, TransformPen(pen, (1, 0, 0, 1, x, 0)))
        x += comp["advance"]
        prev = g.name if g.unicodes and g.unicodes[0] != 0x20 else None
    arr = pen.array(width=int(x * scale) + 10, height=int(1100 * scale),
                    transform=Transform(scale, 0, 0, scale, 5, 260 * scale), contain=False)
    img = Image.fromarray(((1 - arr) * 255).astype("uint8"))
    rows.append((f"{os.path.basename(path)} @{w or 400}{' kerned' if kern else ''}", img))

label_w = 230
W = max(im.width for _, im in rows) + label_w
H = sum(im.height for _, im in rows)
sheet = Image.new("L", (W, H), 255)
dr = ImageDraw.Draw(sheet)
y = 0
for name, im in rows:
    sheet.paste(im, (label_w, y))
    dr.text((8, y + im.height // 2 - 6), name, fill=110, font=ImageFont.load_default())
    y += im.height
sheet.save(out)
print("saved", out)
