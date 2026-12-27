"""Merge a Cyrillic companion into a Latin font: one file per weight.

usage: merge_cyrillic.py BASE.ttf COMPANION.ttf OUT.ttf [--note "..."]

* Cyrillic letters that look like Latin ones (А В Е К М Н О Р С Т Х а е о р с у х,
  Ѕ І Ј ѕ і ј, Ё Ї ё ї, Ў ў if the base has Ŭ ŭ) are mapped to the base font's own
  glyphs, so they are the designer's letters and inherit the designer's kerning.
* Every other Cyrillic letter (and № if the base lacks it) is copied from the
  companion.
* Kerning for the copied letters: each side gets the Latin letter whose side has
  the most similar shape (same case), and the pair takes the designer's value for
  that Latin pair, against letters, digits and punctuation. Added to GPOS (one
  pair lookup, Cyrillic script registered) and to the legacy `kern` table.
* U+02BC (Ukrainian apostrophe), U+2010 and U+2011 (no-break hyphen) mapped to the
  font's own ’ and - when it lacks them.
* OS/2 Unicode ranges and code page 1251 are set.
"""
import argparse
import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np
import uharfbuzz as hb
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otTables as ot

from game_kern import ROW, Y0, add_gpos_lookup, kern_table, profiles

TWINS = {"А": "A", "В": "B", "Е": "E", "К": "K", "М": "M", "Н": "H", "О": "O", "Р": "P", "С": "C",
         "Т": "T", "Х": "X", "Ѕ": "S", "І": "I", "Ј": "J", "Ё": "Ë", "Ї": "Ï",
         "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "у": "y", "х": "x", "ѕ": "s", "і": "i",
         "ј": "j", "ё": "ë", "ї": "ï"}
EXTRA = "№₽"
ALIASES = {0x02BC: 0x2019, 0x2010: 0x002D, 0x2011: 0x002D}
# Cyrillic letters = a look-alike Latin letter + a mark: built from the base font's letter
# plus the companion's mark
COMPOSE = {"ў": "y"}
# Kerning classes for Cyrillic letters by side shape (left side | right side), the way
# Cyrillic is usually kerned off a Latin design; letters not listed get the Latin
# letter whose side profile is closest.
SIDES = {
    "Б": "HB", "Г": "HT", "Ґ": "HT", "Д": "HH", "Ж": "XK", "З": "SB", "И": "HH", "Й": "HH", "Л": "JH",
    "П": "HH", "У": "YY", "Ў": "YY", "Ф": "OO", "Ц": "HH", "Ч": "UH", "Ш": "HH", "Щ": "HH", "Ъ": "TB",
    "Ы": "HH", "Ь": "HB", "Э": "SO", "Ю": "HO", "Я": "OH", "Є": "OC", "№": "HO",
    "б": "oo", "в": "no", "г": "nr", "ґ": "nr", "д": "nn", "ж": "xx", "з": "so", "и": "nn", "й": "nn",
    "к": "nk", "л": "nn", "м": "nn", "н": "nn", "п": "nn", "т": "tf", "ф": "oo", "ц": "nn", "ч": "un",
    "ш": "nn", "щ": "nn", "ъ": "tb", "ы": "nn", "ь": "nb", "э": "so", "ю": "no", "я": "on", "є": "oc",
    "ў": "yy",
}
LATIN = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
PARTNERS = LATIN + "0123456789" + ".,:;!?«»„“”‘’‚'\"()[]{}-–—…/*&" + "".join(chr(c) for c in range(0x400, 0x460))


def designer_kern(base_bytes):
    font = hb.Font(hb.Face(hb.Blob(base_bytes)))
    cache = {}

    def k(a, b):
        if (a, b) not in cache:
            buf = hb.Buffer()
            buf.add_str(a + b)
            buf.guess_segment_properties()
            hb.shape(font, buf, {"kern": True, "liga": False, "clig": False, "calt": False})
            info, pos = buf.glyph_infos, buf.glyph_positions
            if len(pos) != 2:
                cache[(a, b)] = 0
            else:
                adv = font.get_glyph_h_advance(info[0].codepoint)
                cache[(a, b)] = (pos[0].x_advance - adv) + pos[1].x_offset
        return cache[(a, b)]
    return k


def side_distance(s1, s2, top):
    z = slice(int((0 - Y0) // ROW), int((top - Y0) // ROW))
    a, b = s1[z].copy(), s2[z].copy()
    a[~np.isfinite(a)] = 1e4
    b[~np.isfinite(b)] = 1e4
    ma, mb = a.min(), b.min()
    na, nb = np.clip(a - ma, 0, 160), np.clip(b - mb, 0, 160)
    return float(np.mean(np.abs(na - nb))) + 0.3 * abs(ma - mb)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("base")
    ap.add_argument("companion")
    ap.add_argument("out")
    ap.add_argument("--note", default="Cyrillic drawn with fontpen (skeleton + pen), SIL OFL 1.1.")
    a = ap.parse_args()

    base_bytes = open(a.base, "rb").read()
    font = TTFont(io.BytesIO(base_bytes))
    comp = TTFont(a.companion)
    bcmap, ccmap = font.getBestCmap(), comp.getBestCmap()
    cgs = comp.getGlyphSet()
    glyf, hmtx = font["glyf"], font["hmtx"]
    order = list(font.getGlyphOrder())
    names = set(order)

    mapping, twins_used, copied = {}, [], []
    for cyr, lat in TWINS.items():
        if ord(lat) in bcmap and ord(cyr) not in bcmap:
            mapping[ord(cyr)] = bcmap[ord(lat)]
            twins_used.append(cyr)
    bgs = font.getGlyphSet()
    for cp, cname in sorted(ccmap.items()):
        if cp in mapping or cp in bcmap:
            continue
        if not (0x400 <= cp <= 0x4FF or chr(cp) in EXTRA):
            continue
        rec = DecomposingRecordingPen(cgs)
        cgs[cname].draw(rec)
        tt = TTGlyphPen(None)
        if chr(cp) in COMPOSE and ord(COMPOSE[chr(cp)]) in bcmap:
            # the base font's letter + the companion's mark (contours above the x-height)
            lat = bcmap[ord(COMPOSE[chr(cp)])]
            brec = DecomposingRecordingPen(bgs)
            bgs[lat].draw(brec)
            brec.replay(tt)
            from fontTools.pens.recordingPen import RecordingPen
            from fontTools.pens.boundsPen import BoundsPen
            xh = font["OS/2"].sxHeight or 490
            contours, curc = [], []
            for op, args in rec.value:
                curc.append((op, args))
                if op in ("closePath", "endPath"):
                    contours.append(curc)
                    curc = []
            dx = (font["hmtx"][lat][0] - comp["hmtx"][cname][0]) / 2
            from fontTools.pens.transformPen import TransformPen
            for c in contours:
                bp = BoundsPen(None)
                for op, args in c:
                    getattr(bp, op)(*args)
                if bp.bounds and bp.bounds[1] > 0.8 * xh:
                    tp = TransformPen(tt, (1, 0, 0, 1, dx, 0))
                    for op, args in c:
                        getattr(tp, op)(*args)
            hm_adv = font["hmtx"][lat][0]
        else:
            rec.replay(tt)
            hm_adv = None
        g = tt.glyph()
        g.recalcBounds(glyf)
        name = cname if cname not in names else f"{cname}.cyr"
        glyf.glyphs[name] = g
        order.append(name)
        names.add(name)
        hmtx[name] = (hm_adv or comp["hmtx"][cname][0], g.xMin if g.numberOfContours else 0)
        mapping[cp] = name
        copied.append(chr(cp))
    font.setGlyphOrder(order)
    glyf.glyphOrder = order
    for t in font["cmap"].tables:
        if t.isUnicode():
            for cp, name in mapping.items():
                t.cmap[cp] = name

    # ---- kerning for the copied letters, by side analogy with the designer's Latin
    cmap = font.getBestCmap()
    cap = font["OS/2"].sCapHeight or 635
    xh = font["OS/2"].sxHeight or 490
    new = {cmap[ord(c)]: c for c in copied}
    lat_glyphs = {cmap[ord(c)]: c for c in LATIN if ord(c) in cmap}
    partner_glyphs = {cmap[ord(c)] for c in PARTNERS if ord(c) in cmap}
    prof = profiles(font, sorted(set(new) | set(lat_glyphs) | partner_glyphs))
    gl = prof[cmap[ord("l")]]
    mid = int((300 - Y0) // ROW)
    clear = max(12.0, 0.2 * ((hmtx[cmap[ord("l")]][0] - gl[1][mid]) - gl[0][mid]))

    def best(g, side):
        ch = new[g]
        lower = ch.islower()
        top = xh if lower else cap
        cands = [(side_distance(prof[g][side], prof[lg][side], top), lc) for lg, lc in lat_glyphs.items()
                 if lc.islower() == lower]
        d, lc = min(cands)
        return lc, d

    analog = {}
    for g, ch in new.items():
        if ch in SIDES and all(ord(c) in bcmap for c in SIDES[ch]):
            analog[ch] = (SIDES[ch][0], SIDES[ch][1])
        else:
            (rl, rd), (ll, ld) = best(g, 1), best(g, 0)
            analog[ch] = (ll, rl)
    dk = designer_kern(base_bytes)
    partners = [c for c in PARTNERS if ord(c) in cmap]
    pairs = {}
    for c1 in partners:
        for c2 in partners:
            if c1 not in new.values() and c2 not in new.values():
                continue                       # existing pairs stay as the designer made them
            a1 = analog[c1][1] if c1 in analog else TWINS.get(c1, c1)
            a2 = analog[c2][0] if c2 in analog else TWINS.get(c2, c2)
            if ord(a1) not in bcmap or ord(a2) not in bcmap:
                continue
            v = dk(a1, a2)
            g1, g2 = cmap[ord(c1)], cmap[ord(c2)]
            if v < 0:                          # never kern a new letter into its neighbour
                d = prof[g1][1] + prof[g2][0]
                if np.isfinite(d).any():
                    gap = float(np.min(d[np.isfinite(d)])) + v
                    if gap < clear:
                        v = min(0, int(v + np.ceil((clear - gap) / 2.0) * 2))
            if v:
                pairs[(g1, g2)] = v
    add_gpos_lookup(font, pairs)
    gpos = font["GPOS"].table
    tags = [s.ScriptTag for s in gpos.ScriptList.ScriptRecord]
    if "cyrl" not in tags:
        src = next((s for s in gpos.ScriptList.ScriptRecord if s.ScriptTag in ("DFLT", "latn")), None)
        if src is not None:
            rec = ot.ScriptRecord()
            rec.ScriptTag = "cyrl"
            rec.Script = src.Script
            gpos.ScriptList.ScriptRecord.append(rec)
            gpos.ScriptList.ScriptRecord.sort(key=lambda r: r.ScriptTag)
            gpos.ScriptList.ScriptCount = len(gpos.ScriptList.ScriptRecord)
    old = {}
    if "kern" in font:
        for st in font["kern"].kernTables:
            for p, v in st.kernTable.items():
                old[p] = old.get(p, 0) + v
    old.update(pairs)
    font["kern"] = kern_table({p: v for p, v in old.items() if v})

    # code points that are the same drawing as one the font has: Ukrainian apostrophe
    # (U+02BC = ’), hyphen and non-breaking hyphen (U+2010, U+2011 = -)
    cmap = font.getBestCmap()
    for cp, src in ALIASES.items():
        if cp not in cmap and src in cmap:
            for t in font["cmap"].tables:
                if t.isUnicode() and (cp <= 0xFFFF or t.format in (12, 13)):
                    t.cmap[cp] = cmap[src]

    os2 = font["OS/2"]
    os2.recalcUnicodeRanges(font)
    os2.ulCodePageRange1 |= 1 << 2            # 1251 Cyrillic
    desc = font["name"].getDebugName(10) or ""
    font["name"].setName((desc + " " if desc else "") + a.note, 10, 3, 1, 0x409)
    font.save(a.out)
    print(f"{os.path.basename(a.out)}: {len(twins_used)} look-alikes from the base, {len(copied)} letters copied, "
          f"{len(pairs)} new kern pairs, kern table {len(old)} pairs")
    return analog


if __name__ == "__main__":
    main()
