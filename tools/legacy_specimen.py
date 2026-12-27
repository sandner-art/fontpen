"""Specimen rendered the way Unity's legacy UI Text draws: FreeType glyphs and
FreeType advances, NO kerning, no shaping, line height = ascender - descender,
words wrapped at ordinary spaces (U+00A0 / U+202F never break).

    python tools/legacy_specimen.py OUT.pdf --block "Title|font.ttf|size|text..." ...
(used by tools/vn_specimen.py)
"""
import freetype
import numpy as np
from PIL import Image, ImageDraw, ImageFont

BREAKABLE = " "


class LegacyFont:
    """One legacy Font plus its importer "Font Names" fallbacks: each character
    comes from the first font that has it; line metrics from the first font."""

    def __init__(self, path, px, fallbacks=()):
        self.faces = []
        for p in [path] + list(fallbacks):
            fc = freetype.Face(p)
            fc.set_pixel_sizes(0, px)
            self.faces.append(fc)
        self.face = self.faces[0]
        self.px = px
        m = self.face.size
        self.asc = m.ascender / 64.0
        self.desc = m.descender / 64.0
        self.cache = {}

    def glyph(self, ch):
        if ch not in self.cache:
            face = next((fc for fc in self.faces if fc.get_char_index(ord(ch))), None)
            if face is None:
                self.cache[ch] = None
            else:
                face.load_char(ch, freetype.FT_LOAD_RENDER | freetype.FT_LOAD_TARGET_LIGHT)
                g = face.glyph
                bm = g.bitmap
                arr = np.array(bm.buffer, dtype=np.uint8).reshape(bm.rows, bm.width) if bm.rows else None
                self.cache[ch] = (arr, g.bitmap_left, g.bitmap_top, g.advance.x / 64.0)
        return self.cache[ch]

    def width(self, s):
        return sum((self.glyph(c) or (None, 0, 0, 0))[3] for c in s)

    def wrap(self, text, maxw, anywhere=False):
        lines = []
        if anywhere:                      # CJK: a line may break between any two characters
            for para in text.split("\n"):
                cur = ""
                for ch in para:
                    if cur and self.width(cur + ch) > maxw:
                        lines.append(cur)
                        cur = ch.lstrip()
                    else:
                        cur += ch
                lines.append(cur)
            return lines
        for para in text.split("\n"):
            words = para.split(BREAKABLE)
            cur = ""
            for w in words:
                trial = w if not cur else cur + " " + w
                if cur and self.width(trial) > maxw:
                    lines.append(cur)
                    cur = w
                else:
                    cur = trial
            lines.append(cur)
        return lines

    def draw(self, canvas, x, baseline, s):
        missing = 0
        for ch in s:
            g = self.glyph(ch)
            if g is None:
                missing += 1
                x += self.px * 0.5
                continue
            arr, left, top, adv = g
            if arr is not None:
                y0 = int(round(baseline - top))
                x0 = int(round(x + left))
                h, w = arr.shape
                ys, xs = max(0, y0), max(0, x0)
                ye, xe = min(canvas.shape[0], y0 + h), min(canvas.shape[1], x0 + w)
                if ye > ys and xe > xs:
                    sub = arr[ys - y0:ye - y0, xs - x0:xe - x0]
                    canvas[ys:ye, xs:xe] = np.maximum(canvas[ys:ye, xs:xe], sub)
            x += adv
        return missing


def render_block(path, px, text, width, line_spacing=1.0, fallbacks=(), anywhere=False):
    f = LegacyFont(path, px, fallbacks)
    lines = f.wrap(text, width, anywhere)
    lh = (f.asc - f.desc) * line_spacing
    top_pad = int(px * 0.25)
    h = int(top_pad + lh * len(lines) + px * 0.1)
    canvas = np.zeros((h, width + 20), np.uint8)
    y = top_pad + f.asc
    for ln in lines:
        f.draw(canvas, 0, y, ln)
        y += lh
    return Image.fromarray(255 - (canvas.astype(np.float32) * 0.92).astype(np.uint8))


def page(blocks, title, label_font, W=1500, margin=60):
    imgs = []
    for label, im in blocks:
        cap = Image.new("L", (W - 2 * margin, 34), 255)
        ImageDraw.Draw(cap).text((0, 8), label, fill=110, font=label_font)
        imgs += [cap, im]
    H = margin * 2 + 60 + sum(i.height + 6 for i in imgs)
    out = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(out)
    d.text((margin, margin - 10), title, fill=20, font=ImageFont.truetype(label_font.path, 30))
    y = margin + 50
    for i in imgs:
        out.paste(i, (margin, y))
        y += i.height + 6
    return out
