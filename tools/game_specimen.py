"""Render localised game text the way TextMeshPro would set it: each character
comes from the first font in a fallback chain that has it, kerning applies inside
runs of one font, lines wrap at spaces, and CJK text wraps between characters
following the kinsoku rules of the line-breaking files.

usage: game_specimen.py STRINGS.json OUTDIR [--langs cs,pl,ru,uk,ja,zh]

STRINGS.json: {lang: {name, brief: [paragraphs], card: [lines], flavor, card2: [lines], cost}}
Writes OUTDIR/<lang>.png (Gemunu chain left, Dosis chain right) and specimen.pdf.
"""
import argparse
import json
import os
import sys

import numpy as np
import uharfbuzz as hb
from fontTools.misc.transform import Transform
from fontTools.pens.freetypePen import FreeTypePen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw

ROOT = os.path.join(os.path.dirname(__file__), "..")
FONTS = {
    "gemunu": os.path.join(ROOT, "out/game/gemunu/GemunuLibreGame-{w}.ttf"),
    "dosis": os.path.join(ROOT, "out/game/dosis/DosisGame-{w}.ttf"),
    "cyr": os.path.join(ROOT, "out/build_cyr/fonts/static/SquarishSansProto-{w}.ttf"),
    "gemunu+": os.path.join(ROOT, "out/merged/gemunu/GemunuLibreGame-{w}.ttf"),
    "dosis+": os.path.join(ROOT, "out/merged/dosis/DosisGame-{w}.ttf"),
    "ja": os.path.join(ROOT, "out/cjk/jp/GemunuGameJP-{w}.ttf"),
    "zh": os.path.join(ROOT, "out/cjk/sc/GemunuGameSC-{w}.ttf"),
    "zh-Hant": os.path.join(ROOT, "out/cjk/tc/GemunuGameTC-{w}.ttf"),
    "ko": os.path.join(ROOT, "out/cjk/kr/GemunuGameKR-{w}.ttf"),
}
UNITY = os.path.join(ROOT, "unity-setup")
LEADING = set(open(os.path.join(UNITY, "LineBreaking Leading Characters.txt"), encoding="utf-8").read())
FOLLOWING = set(open(os.path.join(UNITY, "LineBreaking Following Characters.txt"), encoding="utf-8").read())

BG, PANEL, CARD, EDGE = (16, 20, 28), (24, 30, 41), (31, 38, 52), (64, 78, 102)
TEXT, DIM, FLAVOR, ACCENT, LABEL = (233, 237, 243), (150, 162, 180), (160, 182, 210), (242, 193, 78), (110, 125, 148)

_cache = {}


class Face:
    def __init__(self, path):
        self.path = path
        self.tt = TTFont(path)
        self.cmap = self.tt.getBestCmap()
        self.gs = self.tt.getGlyphSet()
        self.order = self.tt.getGlyphOrder()
        self.upem = self.tt["head"].unitsPerEm
        self.hb = hb.Font(hb.Face(hb.Blob.from_file_path(path)))


def face(path):
    if path not in _cache:
        _cache[path] = Face(path)
    return _cache[path]


def chain_for(family, lang, weight):
    keys = [family] + ([] if family.endswith("+") else ["cyr"]) + ([lang] if lang in ("ja", "zh", "zh-Hant", "ko") else [])
    return [face(FONTS[k].format(w=weight)) for k in keys]


def is_cjk(c):
    o = ord(c)
    return (0x3000 <= o <= 0x30FF or 0x3400 <= o <= 0x9FFF or 0xF900 <= o <= 0xFAFF or 0xFF00 <= o <= 0xFFEF)


def runs(text, chain, missing):
    out, prev = [], 0
    for ch in text:
        if ch == " ":
            k = prev
        else:
            k = next((i for i, f in enumerate(chain) if ord(ch) in f.cmap), None)
            if k is None:
                missing.add(ch)
                k = 0
        if out and out[-1][0] == k:
            out[-1][1] += ch
        else:
            out.append([k, ch])
        prev = k
    return out


def shape(text, chain, size, missing):
    """-> list of (face, glyph name, x px) and total advance in px."""
    x, glyphs = 0.0, []
    for k, s in runs(text, chain, missing):
        f = chain[k]
        buf = hb.Buffer()
        buf.add_str(s)
        buf.guess_segment_properties()
        hb.shape(f.hb, buf, {"liga": False, "clig": False, "calt": False, "kern": True})
        sc = size / f.upem
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            glyphs.append((f, f.order[info.codepoint], x + pos.x_offset * sc, sc))
            x += pos.x_advance * sc
    return glyphs, x


def tokens(text):
    out, cur = [], ""
    for i, c in enumerate(text):
        cur += c
        n = text[i + 1] if i + 1 < len(text) else ""
        if not n:
            break
        if c == " " or ((is_cjk(c) or is_cjk(n)) and n not in FOLLOWING and c not in LEADING and n != " "):
            out.append(cur)
            cur = ""
    if cur:
        out.append(cur)
    return out


def wrap(text, chain, size, width, missing):
    lines, cur = [], ""
    for t in tokens(text):
        trial = cur + t
        if cur and shape(trial.rstrip(" "), chain, size, missing)[1] > width:
            lines.append(cur.rstrip(" "))
            cur = t
        else:
            cur = trial
    if cur.strip():
        lines.append(cur.rstrip(" "))
    return lines


def draw_line(canvas, text, chain, size, x0, baseline, color, missing):
    glyphs, adv = shape(text, chain, size, missing)
    if not glyphs:
        return adv
    pen = FreeTypePen(None)
    for f, gname, x, sc in glyphs:
        rec = DecomposingRecordingPen(f.gs)
        f.gs[gname].draw(rec)
        rec.replay(TransformPen(pen, (sc, 0, 0, sc, x, 0)))
    h = int(size * 1.6)
    w = int(adv + size)
    desc = int(size * 0.45)
    arr = np.clip(pen.array(width=w, height=h, transform=Transform(1, 0, 0, 1, 0, desc), contain=False), 0, 1)
    top = int(baseline - (h - desc))
    H, W = canvas.shape[:2]
    y0, y1 = max(0, top), min(H, top + h)
    xa, xb = max(0, int(x0)), min(W, int(x0) + w)
    a = arr[y0 - top:y1 - top, xa - int(x0):xb - int(x0)][..., None]
    canvas[y0:y1, xa:xb] = canvas[y0:y1, xa:xb] * (1 - a) + np.array(color, np.float32) * a
    return adv


def paragraph(canvas, text, chain, size, x, y, width, color, missing, lh=1.42):
    for line in wrap(text, chain, size, width, missing):
        y += size * lh
        draw_line(canvas, line, chain, size, x, y, color, missing)
    return y


def column(canvas, d, family, lang, x, y, width, missing):
    reg, light, semi, bold = (chain_for(family, lang, w) for w in ("Regular", "Light", "SemiBold", "Bold"))
    title = {"gemunu": "Gemunu Libre Game", "dosis": "Dosis Game",
             "gemunu+": "Gemunu Libre Game (one file)", "dosis+": "Dosis Game (one file)"}[family]
    note = "Cyrillic from the Gemunu-style companion · no Dosis Cyrillic yet" if (family == "dosis" and lang in ("ru", "uk")) else (
        "Japanese / Chinese fonts are matched to Gemunu" if (family.startswith("dosis") and lang in ("ja", "zh")) else "")
    y = paragraph(canvas, title, bold, 30, x, y, width, ACCENT, missing)
    if note:
        y = paragraph(canvas, note, reg, 19, x, y, width, DIM, missing)
    y += 18
    # mission briefing panel
    py0 = y
    yy = y + 6
    yy = paragraph(canvas, "BRIEFING", semi, 18, x + 26, yy, width - 52, LABEL, missing)
    for p in d["brief"]:
        yy = paragraph(canvas, p, reg, 27, x + 26, yy + 6, width - 52, TEXT, missing)
    panel_end = yy + 26
    # card
    cy = panel_end + 34
    cyy = cy + 6
    cyy = paragraph(canvas, "CARD", semi, 18, x + 26, cyy, width - 52, LABEL, missing)
    for line in d["card"]:
        cyy = paragraph(canvas, line, reg, 27, x + 26, cyy + 4, width - 52, TEXT, missing)
    cyy = paragraph(canvas, d["flavor"], light, 26, x + 26, cyy + 14, width - 52, FLAVOR, missing)
    for line in d["card2"]:
        cyy = paragraph(canvas, line, reg, 27, x + 26, cyy + 4, width - 52, TEXT, missing)
    cyy = paragraph(canvas, d["cost"], bold, 29, x + 26, cyy + 14, width - 52, ACCENT, missing)
    card_end = cyy + 26
    return (py0, panel_end), (cy, card_end), card_end


FAMILIES = ("gemunu", "dosis")


def render(lang, d, out):
    W, colw, margin, gut = 1800, 800, 70, 60
    H = 2600
    canvas = np.zeros((H, W, 3), np.float32) + np.array(BG, np.float32)
    missing = set()
    # boxes are drawn first on a throwaway pass to know their size, then text on top
    for pass_ in (0, 1):
        if pass_:
            img = Image.fromarray(canvas.astype(np.uint8))
            dr = ImageDraw.Draw(img)
            for (p0, p1), (c0, c1), x in boxes:
                dr.rounded_rectangle([x, p0, x + colw, p1], radius=14, fill=PANEL, outline=EDGE, width=2)
                dr.rounded_rectangle([x, c0, x + colw, c1], radius=22, fill=CARD, outline=ACCENT, width=3)
            canvas = np.asarray(img, dtype=np.float32).copy()
        y = 30
        y = paragraph(canvas, f"{d['name']}", chain_for("gemunu", lang, "Bold"), 44, margin, y, W - 2 * margin, TEXT, missing)
        y += 30
        boxes, bottom = [], 0
        for k, fam in enumerate(FAMILIES):
            x = margin + k * (colw + gut)
            pb, cb, end = column(canvas, d, fam, lang, x, y, colw, missing)
            boxes.append((pb, cb, x))
            bottom = max(bottom, end)
        if not pass_:
            canvas[:] = np.array(BG, np.float32)
    img = Image.fromarray(canvas[: int(bottom) + 50].astype(np.uint8))
    img.save(out)
    return img, missing


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("strings")
    ap.add_argument("outdir")
    ap.add_argument("--langs", default="")
    ap.add_argument("--families", default="gemunu,dosis", help="two of gemunu, dosis, gemunu+, dosis+ (+ = merged file)")
    a = ap.parse_args()
    global FAMILIES
    FAMILIES = tuple(a.families.split(","))
    data = json.load(open(a.strings, encoding="utf-8"))
    langs = [l for l in (a.langs.split(",") if a.langs else data)]
    os.makedirs(a.outdir, exist_ok=True)
    pages = []
    for lang in langs:
        img, missing = render(lang, data[lang], os.path.join(a.outdir, f"{lang}.png"))
        pages.append(img.convert("RGB"))
        print(f"{lang}: {img.size[0]}x{img.size[1]}" + (f"  MISSING: {''.join(sorted(missing))}" if missing else "  all characters covered"))
    pages[0].save(os.path.join(a.outdir, "specimen.pdf"), save_all=True, append_images=pages[1:], resolution=150)


if __name__ == "__main__":
    main()
