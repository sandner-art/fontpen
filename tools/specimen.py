"""Render a specimen from built font files (static weights + variable font)."""
import glob
import os
import sys

from PIL import Image, ImageDraw, ImageFont

build, out = sys.argv[1], sys.argv[2]
ref = sys.argv[3] if len(sys.argv) > 3 else None
TEXT = "HOTEL FIELD  blend phone humid noble"
W, size = 1500, 64
label = ImageFont.load_default()

rows = []
order = ["ExtraLight", "Light", "Regular", "Medium", "SemiBold", "Bold", "ExtraBold"]
for style in order:
    p = os.path.join(build, "fonts", "static", f"SquarishSansProto-{style}.ttf")
    rows.append((f"static {style}", ImageFont.truetype(p, size)))
vf = glob.glob(os.path.join(build, "fonts", "variable", "*.ttf"))[0]
for w in (250, 450, 650, 800):
    f = ImageFont.truetype(vf, size)
    f.set_variation_by_axes([w])
    rows.append((f"variable wght {w}", f))
if ref:
    for w in (200, 400, 800):
        rows.append((f"reference {w}", ImageFont.truetype(ref.replace("{w}", str(w)), size)))

line_h = int(size * 1.25)
img = Image.new("RGB", (W, line_h * len(rows) + 20), "white")
d = ImageDraw.Draw(img)
y = 10
for i, (name, f) in enumerate(rows):
    if name.startswith("variable") and not rows[i - 1][0].startswith("variable"):
        d.line([(0, y - 4), (W, y - 4)], fill=(210, 210, 210))
    if name.startswith("reference") and not rows[i - 1][0].startswith("reference"):
        d.line([(0, y - 4), (W, y - 4)], fill=(210, 210, 210))
    color = (150, 60, 60) if name.startswith("reference") else (20, 20, 20)
    d.text((10, y + line_h // 2 - 8), name, fill=(120, 120, 120), font=label)
    d.text((170, y), TEXT, font=f, fill=color)
    y += line_h
img.save(out)
print("saved", out)
