"""Specimens rendered from the built font files: HarfBuzz shapes the text (GPOS
kerning, as browsers and most engines do) and the glyph outlines are drawn
straight from the TTF. The legacy kern table carries the same values."""
import os
import sys

import numpy as np
import uharfbuzz as hb
from fontTools.misc.transform import Transform
from fontTools.pens.freetypePen import FreeTypePen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

build, outdir, scratch = sys.argv[1], sys.argv[2], sys.argv[3]
static = os.path.join(build, "fonts", "static")
fam = "SquarishSansProto"
label = ImageFont.load_default()


class Line:
    def __init__(self, style, size, kerned=True):
        self.path = os.path.join(static, f"{fam}-{style}.ttf")
        self.size, self.kerned = size, kerned
        self.tt = TTFont(self.path)
        self.gs = self.tt.getGlyphSet()
        self.order = self.tt.getGlyphOrder()
        self.hbfont = hb.Font(hb.Face(hb.Blob.from_file_path(self.path)))

    def render(self, text, color, height):
        buf = hb.Buffer(); buf.add_str(text); buf.guess_segment_properties()
        hb.shape(self.hbfont, buf, {"kern": self.kerned})
        pen = FreeTypePen(self.gs)
        x = 0
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            self.gs[self.order[info.codepoint]].draw(TransformPen(pen, (1, 0, 0, 1, x + pos.x_offset, 0)))
            x += pos.x_advance
        sc = self.size / 1000.0
        arr = pen.array(width=int(x * sc) + 4, height=height,
                        transform=Transform(sc, 0, 0, sc, 0, 0.25 * height), contain=False)
        rgba = np.zeros(arr.shape + (4,), np.uint8)
        rgba[..., :3] = color
        rgba[..., 3] = (np.clip(arr, 0, 1) * 255).astype(np.uint8)
        return Image.fromarray(rgba, "RGBA")


def font(style, size, kerned=True):
    return Line(style, size, kerned)


def sheet(rows, width, path):
    h = sum(r[2] for r in rows) + 20
    img = Image.new("RGB", (width, h), "white")
    d = ImageDraw.Draw(img)
    y = 10
    for name, (text, f, color), lh in rows:
        d.text((10, y + lh // 2 - 8), name, fill=(130, 130, 130), font=label)
        im = f.render(text, color, lh)
        img.paste(im, (150, y), im)
        y += lh
    img.save(path)
    print("saved", path)


ink = (20, 20, 20)
rows = [
    ("Regular", ("АБВГҐДЕЁЖЗИЙКЛМНОПРСТУЎФХЦЧШЩЪЫЬЭЮЯЄІЇ", font("Regular", 54), ink), 72),
    ("Regular", ("абвгґдеёжзийклмнопрстуўфхцчшщъыьэюяєії", font("Regular", 54), ink), 72),
    ("ExtraBold", ("АБВГҐДЕЁЖЗИЙКЛМНОПРСТУЎФХЦЧШЩЪЫЬЭЮЯЄІЇ", font("ExtraBold", 54), ink), 72),
    ("ExtraBold", ("абвгґдеёжзийклмнопрстуўфхцчшщъыьэюяєії", font("ExtraBold", 54), ink), 80),
    ("Light · RU", ("Съешь же ещё этих мягких французских булок да выпей чаю", font("Light", 46), ink), 64),
    ("Medium · UK", ("Чуєш їх доцю га Кумедна ж ти прощайся без ґольфів", font("Medium", 46), ink), 64),
    ("SemiBold · BE", ("У Іўі худы жвавы чорт у зялёнай камізэльцы", font("SemiBold", 46), ink), 64),
    ("Bold · UI", ("ГЛАВНОЕ МЕНЮ  НАСТРОЙКИ  ПРОДОЛЖИТЬ  ВЫХОД", font("Bold", 46), ink), 64),
]
sheet(rows, 1600, os.path.join(outdir, "specimen_cyrillic.png"))

txt = "ТАРА Тт Кто ГЛАВА Гд ЧАТ РЯД Утро ГОТОВО"
red = (170, 60, 60)
rows = [
    ("Regular, no kern", (txt, font("Regular", 64, False), red), 84),
    ("Regular, kerned", (txt, font("Regular", 64), ink), 96),
    ("ExtraBold, no kern", (txt, font("ExtraBold", 64, False), red), 84),
    ("ExtraBold, kerned", (txt, font("ExtraBold", 64), ink), 90),
]
sheet(rows, 1600, os.path.join(outdir, "kerning_before_after.png"))
