"""Export drawing sheets: blank templates to draw on, trace-over (ghost) sheets,
or proof sheets that show a finished font (or a .fpn design) glyph by glyph.

usage:
  sheet_export.py OUT --preset latin,digits                         # blank template
  sheet_export.py OUT --preset cyrillic --font MyFont-Regular.ttf --mode ghost
  sheet_export.py OUT --from-font --font GemunuLibreGame-Regular.ttf   # proof every glyph
  sheet_export.py OUT --chars "ДдЖж" --design designs/squarish_cyrillic.fpn@400 --mode proof

Writes OUT.pdf (print at 100%, no scaling), OUT-p1.png ... and OUT.json (the layout;
keep it next to the scans, sheet_import.py needs it).

Modes:  blank  guides only (default without --font/--design)
        ghost  glyphs in light grey to trace over; the importer ignores the grey
        proof  glyphs in black with advance-width lines, label with the advance;
               characters the font lacks are crossed out in red (coverage check)
Presets: latin digits punct eu cyrillic kana (comma-separated, combined in order)
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np
from fontTools.misc.transform import Transform
from fontTools.pens.freetypePen import FreeTypePen
from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont

from fontpen.sheet import BORDER, GUIDE, GUIDE_LIGHT, PAGES, Layout, code_bits, draw_marker

PRESETS = {
    "latin": "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz",
    "digits": "0123456789",
    "punct": ".,:;!?¿¡'\"‘’‚“”„«»‹›-–—()[]{}/\\&@#%*+=<>_…·•€$£¥₽№",
    "eu": ("ÁÄÀÂÃÅĄĆČÇĎÉĚËÈÊĘÍÎÏĹĽŁŃŇÑÓÖÔÒÕŐŒŔŘŚŠŞȘŤŢȚÚŮÜÙÛŰÝŸŹŻŽ"
           "áäàâãåąćčçďéěëèêęíîïĺľłńňñóöôòõőœŕřśšşșťţțúůüùûűýÿźżžß"),
    "cyrillic": ("АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдеёжзийклмнопрстуфхцчшщъыьэюя"
                 "ЄІЇҐЎєіїґў"),
    "kana": "".join(chr(c) for c in list(range(0x3041, 0x3097)) + [0x309D, 0x309E]
                    + list(range(0x30A1, 0x30FB)) + [0x30FC, 0x30FD, 0x30FE]),
}

LABEL_FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
               "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"]


class Labels:
    """Draw label text with a per-character font fallback."""

    def __init__(self, size):
        self.fonts = []
        for p in LABEL_FONTS:
            if os.path.exists(p):
                cmap = TTFont(p, fontNumber=0).getBestCmap()
                self.fonts.append((ImageFont.truetype(p, size, index=0), cmap))
        self.size = size

    def draw(self, d, xy, text, fill):
        x, y = xy
        for ch in text:
            font = next((f for f, cm in self.fonts if ord(ch) in cm), self.fonts[0][0] if self.fonts else None)
            if font is None:
                return
            d.text((x, y), ch, font=font, fill=fill)
            x += font.getlength(ch)


class GlyphSource:
    """Glyphs from a font file or a .fpn design (in 1000-unit coordinates)."""

    def __init__(self, font=None, design=None):
        self.kind = None
        if font:
            self.kind = "font"
            tt = TTFont(font)
            if "fvar" in tt:
                from fontTools.varLib.instancer import instantiateVariableFont
                tt = instantiateVariableFont(tt, {"wght": 400})
            self.tt, self.cmap, self.gs = tt, tt.getBestCmap(), tt.getGlyphSet()
            self.k = 1000.0 / tt["head"].unitsPerEm
            self.name = os.path.basename(font)
        elif design:
            from fontpen.dsl import Design
            path, _, w = design.partition("@")
            self.kind = "design"
            self.d = Design.load(path)
            self.master = self.d.add_instance(f"sheet{w or 400}", float(w or 400))
            self.by_cp = {u: g for g in self.d.glyphs for u in g.unicodes}
            self.cmap = self.by_cp
            self.k = 1.0
            self.name = f"{os.path.basename(path)}@{w or 400}"

    def has(self, cp):
        return self.kind is not None and cp in self.cmap

    def metrics(self):
        if self.kind == "font":
            from fontTools.pens.boundsPen import BoundsPen

            def edge(chars, top):
                for c in chars:
                    if ord(c) in self.cmap:
                        b = BoundsPen(self.gs)
                        self.gs[self.cmap[ord(c)]].draw(b)
                        if b.bounds:
                            return b.bounds[3] if top else b.bounds[1]
                return None
            os2 = self.tt["OS/2"]
            m = dict(cap=getattr(os2, "sCapHeight", 0) or edge("HIEТ", True),
                     xh=getattr(os2, "sxHeight", 0) or edge("xzuх", True),
                     asc=edge("dlhbб", True), desc=edge("pqдр", False))
            return {k: round(v * self.k) for k, v in m.items() if v}
        if self.kind == "design":
            ns, _ = self.d.master_ns(self.master)
            return {k: ns[k] for k in ("cap", "xh", "asc", "desc") if k in ns}
        return {}

    def draw(self, cp, pen, dx):
        """Draw glyph shifted by dx (units); returns the advance width."""
        from fontTools.pens.transformPen import TransformPen
        tp = TransformPen(pen, (self.k, 0, 0, self.k, dx, 0))
        if self.kind == "font":
            from fontTools.pens.recordingPen import DecomposingRecordingPen
            g = self.gs[self.cmap[cp]]
            rec = DecomposingRecordingPen(self.gs)
            g.draw(rec)
            rec.replay(tp)
            return g.width * self.k
        from fontpen.outline import draw_glyph
        comp = self.d.compile_glyph(self.by_cp[cp], self.master)
        draw_glyph(comp, tp)
        return comp["advance"]

    def advance(self, cp):
        if self.kind == "font":
            return self.gs[self.cmap[cp]].width * self.k
        return self.d.compile_glyph(self.by_cp[cp], self.master)["advance"]


def render_page(layout, idx, src, labels, small):
    W, H = layout.size
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    for k, (cx, cy) in enumerate(layout.marker_centers()):
        draw_marker(d, cx, cy, layout.marker, dot=(k == 0))
    for bit, (cx, cy) in zip(code_bits(idx), layout.code_cells()):
        if bit:
            d.rectangle([cx - 14, cy - 14, cx + 14, cy + 14], fill=(0, 0, 0))
        else:
            d.rectangle([cx - 14, cy - 14, cx + 14, cy + 14], outline=(215, 215, 215), width=2)
    tx = layout.code_cells()[-1][0] + 50
    ty = layout.margin + 8
    head = f"fontpen sheet · {layout.title} · page {idx + 1}/{len(layout.pages)} · {layout.mode}"
    labels.draw(d, (tx, ty), head, (90, 90, 90))
    hint = {"blank": "Black pen or marker. Sit letters on the dark blue baseline; keep corner marks visible.",
            "ghost": "Trace over the grey letters with a black pen or marker; keep corner marks visible.",
            "proof": f"Proof of {layout.source}: red lines = advance width, crossed = missing."}[layout.mode]
    small.draw(d, (tx, ty + 46), hint, (130, 130, 130))
    m = layout.metrics
    guides = [(0, GUIDE, 4), (m.get("xh"), GUIDE, 2), (m.get("cap"), GUIDE, 2),
              (m.get("asc"), GUIDE_LIGHT, 1), (m.get("desc"), GUIDE_LIGHT, 1)]
    s = layout.grid()["s"]
    for i, cp in enumerate(layout.pages[idx]):
        cell, box = layout.cell(i)
        d.rectangle(cell, outline=BORDER, width=2)
        d.line([(cell[0], cell[1] + layout.label_h), (cell[2], cell[1] + layout.label_h)], fill=(225, 225, 225), width=1)
        ch = chr(cp)
        labels.draw(d, (cell[0] + 10, cell[1] + 6), ch, (60, 60, 60))
        info = f"U+{cp:04X}"
        if layout.mode == "proof" and src.has(cp):
            info += f"  adv {src.advance(cp):.0f}"
        small.draw(d, (cell[0] + 52, cell[1] + 14), info, (140, 140, 140))
        for y, col, wd in guides:
            if y is None:
                continue
            _, py = layout.u2p(box, 0, y)
            d.line([(box[0], py), (box[2], py)], fill=col, width=wd)
        if layout.mode == "blank":
            continue
        if not src.has(cp):
            if layout.mode == "proof":
                d.line([(box[0], box[1]), (box[2], box[3])], fill=(235, 120, 120), width=3)
                d.line([(box[0], box[3]), (box[2], box[1])], fill=(235, 120, 120), width=3)
                small.draw(d, (box[0] + 8, box[3] - 40), "missing", (220, 80, 80))
            continue
        adv = src.advance(cp)
        dx = (layout.ux[0] + layout.ux[1] - adv) / 2
        bw, bh = int(box[2] - box[0]), int(box[3] - box[1])
        pen = FreeTypePen(None)
        src.draw(cp, pen, dx)
        arr = pen.array(width=bw, height=bh, transform=Transform(s, 0, 0, s, -layout.ux[0] * s, -layout.uy[0] * s),
                        contain=False)
        a = np.clip(arr, 0, 1)
        tone = 0 if layout.mode == "proof" else 212
        region = np.asarray(img.crop((int(box[0]), int(box[1]), int(box[0]) + bw, int(box[1]) + bh)), dtype=np.float32)
        region = region * (1 - a[..., None]) + tone * a[..., None]
        img.paste(Image.fromarray(region.astype(np.uint8)), (int(box[0]), int(box[1])))
        if layout.mode == "proof":
            for xu in (dx, dx + adv):
                px, _ = layout.u2p(box, xu, 0)
                d.line([(px, box[1]), (px, box[3])], fill=(240, 150, 150), width=1)
    return img


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", help="output prefix, e.g. sheets/latin")
    ap.add_argument("--chars", default="")
    ap.add_argument("--preset", default="")
    ap.add_argument("--from-font", action="store_true", help="every character of --font/--design")
    ap.add_argument("--font")
    ap.add_argument("--design", help="DESIGN.fpn[@weight]")
    ap.add_argument("--mode", choices=["blank", "ghost", "proof"])
    ap.add_argument("--cols", type=int, default=6, help="6 = 36 cells per A4 page, 4 = bigger cells")
    ap.add_argument("--paper", choices=list(PAGES), default="a4")
    ap.add_argument("--title", default="")
    ap.add_argument("--metrics", default="", help="cap=635,xh=490,asc=675,desc=-190 (blank sheets)")
    a = ap.parse_args()

    src = GlyphSource(a.font, a.design)
    mode = a.mode or ("proof" if src.kind else "blank")
    if mode != "blank" and not src.kind:
        sys.exit("--mode ghost/proof needs --font or --design")
    chars = a.chars
    for p in filter(None, a.preset.split(",")):
        if p not in PRESETS:
            sys.exit(f"unknown preset '{p}' (have: {', '.join(PRESETS)})")
        chars += PRESETS[p]
    cps = []
    if a.from_font:
        cps = sorted(c for c in src.cmap if c > 0x20 and not (0x7F <= c < 0xA0) and c not in (0xAD, 0x200B))
    for c in chars:
        if ord(c) not in cps and not c.isspace():
            cps.append(ord(c))
    if not cps:
        sys.exit("no characters: use --chars, --preset or --from-font")

    metrics = dict(cap=635, xh=490, asc=675, desc=-190)
    metrics.update(src.metrics())
    for kv in filter(None, a.metrics.split(",")):
        k, v = kv.split("=")
        metrics[k.strip()] = float(v)
    layout = Layout(page=PAGES[a.paper], cols=a.cols, metrics=metrics, mode=mode,
                    title=a.title or os.path.basename(a.out), source=src.name if src.kind else "")
    layout.uy = (min(-260.0, metrics["desc"] - 70), max(900.0, metrics["asc"] + 200, metrics["cap"] + 265))
    if layout.cols <= 4:
        layout.ux = (0.0, 1100.0)
    per = layout.per_page()
    layout.pages = [cps[i:i + per] for i in range(0, len(cps), per)]

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    labels, small = Labels(30), Labels(22)
    pages = [render_page(layout, i, src, labels, small) for i in range(len(layout.pages))]
    for i, p in enumerate(pages):
        p.save(f"{a.out}-p{i + 1}.png")
    pages[0].save(f"{a.out}.pdf", save_all=True, append_images=pages[1:], resolution=layout.dpi)
    layout.to_json(f"{a.out}.json")
    missing = [c for c in cps if src.kind and not src.has(c)]
    print(f"{a.out}.pdf: {len(pages)} page(s), {len(cps)} cells, mode {mode}"
          + (f", {len(missing)} missing in {src.name}: " + "".join(chr(c) for c in missing[:80]) if missing else ""))


if __name__ == "__main__":
    main()
