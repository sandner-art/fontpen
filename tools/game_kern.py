"""Make game-ready static fonts from a (variable) font: legacy kern table for
FreeType-based engines (Unity TextMeshPro), accent-collision fixes for the
chosen languages, missing spaces added.

usage: game_kern.py INPUT.ttf OUTDIR --family "New Family" --source-family "Old Family"
                    [--weights 200,300,400,500,600,700,800] [--langs en,cs,sk,pl,es,fr,de,it,pt,ro,hu,nl]

Per weight:
  1. static instance (names updated), family renamed (OFL: modified versions
     should carry a different name)
  2. U+202F narrow no-break space and U+2009 thin space added if missing
  3. pair kerning for every pair of the language character set, read with
     HarfBuzz from the font's own GPOS (the designer's kerning)
  4. collision check over the full glyph height: pairs involving accented or
     language-specific letters that come closer than a clearance in the accent
     or descender zone get extra space; ASCII pairs are only corrected when
     their existing kerning caused the collision
  5. corrections added to GPOS (one extra pair lookup) and the complete pair
     list written as a format-0 `kern` table (split into subtables of at most
     10,000 pairs; FreeType adds subtable values together)
"""
import argparse
import io
import os
import sys

import numpy as np
import uharfbuzz as hb
from fontTools.misc.transform import Transform
from fontTools.otlLib.builder import buildPairPosGlyphs, buildValue
from fontTools.pens.freetypePen import FreeTypePen
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables import otTables as ot
from fontTools.ttLib.tables._g_l_y_f import Glyph
from fontTools.ttLib.tables._k_e_r_n import KernTable_format_0
from fontTools.varLib.instancer import instantiateVariableFont

LANG = {
    "en": "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
          ".,:;!?'\"()[]-/&@#%*+=<>_",
    "cs": "ÁáČčĎďÉéĚěÍíŇňÓóŘřŠšŤťÚúŮůÝýŽž„“‚‘",
    "pl": "ĄąĆćĘęŁłŃńÓóŚśŹźŻż„”«»",
    "es": "ÁáÉéÍíÑñÓóÚúÜü¿¡«»ªº",
    "fr": "ÀàÂâÆæÇçÉéÈèÊêËëÎîÏïÔôŒœÙùÛûÜüŸÿ«»‹›",
    "de": "ÄäÖöÜüß„“",
    "sk": "ÁáÄäČčĎďÉéÍíĹĺĽľŇňÓóÔôŔŕŠšŤťÚúÝýŽž„“",
    "it": "ÀàÈèÉéÌìÍíÎîÒòÓóÙùÚú«»",
    "pt": "ÁáÂâÃãÀàÇçÉéÊêÍíÓóÔôÕõÚú«»ªº",
    "ro": "ĂăÂâÎîȘșȚț„”",
    "hu": "ÁáÉéÍíÓóÖöŐőÚúÜüŰű„”",
    "nl": "ÉéËëÏïÓóÖöÜü",
    "vi": "ĂăÂâĐđÊêÔôƠơƯư" + "".join(chr(c) for c in range(0x1EA0, 0x1EFA))
          + "ÀÁÃÈÉÌÍÒÓÕÙÚÝàáãèéìíòóõùúýĨĩŨũ₫",
}
EXTRA = "–—…’‘“”€  "
ROW, Y0, Y1 = 4, -350, 1150
NAMES = {200: "ExtraLight", 300: "Light", 400: "Regular", 500: "Medium",
         600: "SemiBold", 700: "Bold", 800: "ExtraBold"}


def add_space(font, cp, name, width):
    cmap_tables = [t for t in font["cmap"].tables if t.isUnicode()]
    if any(cp in t.cmap for t in cmap_tables):
        return False
    order = font.getGlyphOrder()
    if name in order:
        name += ".game"
    font.setGlyphOrder(order + [name])
    g = Glyph()
    g.numberOfContours = 0
    font["glyf"][name] = g
    font["hmtx"][name] = (width, 0)
    for t in cmap_tables:
        if t.format in (4, 12, 6, 0) or cp <= 0xFFFF:
            t.cmap[cp] = name
    if "post" in font and hasattr(font["post"], "extraNames"):
        pass
    return True


def rename(font, old, new):
    old_ps, new_ps = old.replace(" ", ""), new.replace(" ", "")
    for rec in font["name"].names:
        if rec.nameID in (0, 7, 13, 14):          # copyright, trademark, licence stay as written
            continue
        s = rec.toUnicode()
        if rec.nameID in (3, 6, 20, 25):          # PostScript-style names
            s2 = s.replace(old_ps, new_ps)
        else:
            s2 = s.replace(old, new)
        if s2 != s:
            rec.string = s2


def profiles(font, glyphs):
    gs = font.getGlyphSet()
    out = {}
    rows = (Y1 - Y0) // ROW
    for gn in glyphs:
        adv = font["hmtx"][gn][0]
        pen = FreeTypePen(gs)
        gs[gn].draw(pen)
        arr = pen.array(width=int(adv + 800), height=rows,
                        transform=Transform(1, 0, 0, 1 / ROW, 400, -Y0 / ROW), contain=False)
        ink = arr[::-1] > 0.35
        left = np.full(rows, np.inf)
        right = np.full(rows, np.inf)    # distance from ink to the advance edge
        for r in np.where(ink.any(axis=1))[0]:
            xs = np.where(ink[r])[0]
            left[r] = xs[0] - 400
            right[r] = adv - (xs[-1] + 1 - 400)
        out[gn] = (left, right)
    return out


def pair_kerning(data, chars, cmap, hmtx):
    font = hb.Font(hb.Face(hb.Blob(data)))
    kern = {}
    for a in chars:
        ga = cmap[ord(a)]
        adv = hmtx[ga][0]
        for b in chars:
            buf = hb.Buffer()
            buf.add_str(a + b)
            buf.guess_segment_properties()
            hb.shape(font, buf, {"kern": True, "liga": False, "clig": False, "calt": False})
            p = buf.glyph_positions
            if len(p) != 2:
                continue
            k = (p[0].x_advance - adv) + p[1].x_offset
            if k:
                kern[(ga, cmap[ord(b)])] = k
    return kern


def add_gpos_lookup(font, deltas):
    """Append one pair-adjustment lookup with `deltas` to every kern feature."""
    if not deltas:
        return
    gpos = font["GPOS"].table
    pairs = {(a, b): (buildValue({"XAdvance": v}), None) for (a, b), v in deltas.items()}
    subtables = buildPairPosGlyphs(pairs, font.getReverseGlyphMap())
    lookup = ot.Lookup()
    lookup.LookupType = 2
    lookup.LookupFlag = 0
    lookup.SubTable = subtables
    lookup.SubTableCount = len(subtables)
    gpos.LookupList.Lookup.append(lookup)
    gpos.LookupList.LookupCount = len(gpos.LookupList.Lookup)
    idx = gpos.LookupList.LookupCount - 1
    for fr in gpos.FeatureList.FeatureRecord:
        if fr.FeatureTag == "kern":
            fr.Feature.LookupListIndex.append(idx)
            fr.Feature.LookupCount = len(fr.Feature.LookupListIndex)


def kern_table(pairs, max_per_sub=10000):
    kern = newTable("kern")
    kern.version = 0
    kern.kernTables = []
    items = sorted(pairs.items())
    for i in range(0, len(items), max_per_sub):
        sub = KernTable_format_0()
        sub.version, sub.format, sub.coverage, sub.tupleIndex = 0, 0, 1, 0
        sub.kernTable = dict(items[i:i + max_per_sub])
        kern.kernTables.append(sub)
    return kern


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("outdir")
    ap.add_argument("--family", required=True)
    ap.add_argument("--source-family", required=True)
    ap.add_argument("--weights", default="200,300,400,500,600,700,800")
    ap.add_argument("--langs", default="en,cs,sk,pl,es,fr,de,it,pt,ro,hu,nl")
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)
    chars = sorted(set("".join(LANG[l] for l in a.langs.split(",")) + EXTRA))
    report = []
    for w in [int(x) for x in a.weights.split(",")]:
        src = TTFont(a.input)
        font = instantiateVariableFont(src, {"wght": w}, updateFontNames=True) if "fvar" in src else src
        space_w = font["hmtx"][font.getBestCmap()[0x20]][0]
        added = [n for cp, n in ((0x202F, "uni202F"), (0x2009, "uni2009"))
                 if add_space(font, cp, n, round(space_w * 0.55))]
        rename(font, a.source_family, a.family)
        if "kern" in font:
            del font["kern"]
        bio = io.BytesIO()
        font.save(bio)
        font = TTFont(io.BytesIO(bio.getvalue()))
        cmap, hmtx = font.getBestCmap(), font["hmtx"]
        present = [c for c in chars if ord(c) in cmap]
        kern = pair_kerning(bio.getvalue(), present, cmap, hmtx)

        glyphs = sorted({cmap[ord(c)] for c in present})
        prof = profiles(font, glyphs)
        gx = cmap[ord("x")]
        xh = Y0 + ROW * (np.where(np.isfinite(prof[gx][0]))[0].max() + 1)
        gl = prof[cmap[ord("l")]]
        mid = (300 - Y0) // ROW
        stem = (hmtx[cmap[ord("l")]][0] - gl[1][mid]) - gl[0][mid]
        clear = max(12.0, 0.2 * stem)
        accent_rows = np.zeros(len(gl[0]), bool)
        accent_rows[int((xh + 20 - Y0) // ROW):] = True
        accent_rows[:int((-20 - Y0) // ROW)] = True

        deltas, examples = {}, []
        for ca in present:
            for cb in present:
                if ca in "  " or cb in "  ":
                    continue
                ga, gb = cmap[ord(ca)], cmap[ord(cb)]
                k = kern.get((ga, gb), 0)
                dist = prof[ga][1] + prof[gb][0]
                if not np.isfinite(dist).any():
                    continue
                d_k = dist + k
                special = not (ca.isascii() and cb.isascii())
                if special:
                    zone = d_k[accent_rows]
                    if not np.isfinite(zone).any():
                        continue
                    m = float(np.min(zone))
                    if m < clear:
                        fix = int(np.ceil((clear - m) / 2.0) * 2)
                        deltas[(ga, gb)] = fix
                        examples.append((ca + cb, k, k + fix))
                elif k < 0:
                    m, m0 = float(np.min(d_k)), float(np.min(dist))
                    if m < clear <= m0:
                        fix = int(np.ceil((clear - m) / 2.0) * 2)
                        deltas[(ga, gb)] = fix
                        examples.append((ca + cb, k, k + fix))
        add_gpos_lookup(font, deltas)
        final = dict(kern)
        for p, v in deltas.items():
            final[p] = final.get(p, 0) + v
        final = {p: v for p, v in final.items() if v}
        font["kern"] = kern_table(final)
        style = NAMES.get(w, str(w))
        out = os.path.join(a.outdir, f"{a.family.replace(' ', '')}-{style}.ttf")
        font.save(out)
        report.append((style, len(kern), len(deltas), len(final), added, examples))
        print(f"{style:10s} designer pairs {len(kern):5d}  collision fixes {len(deltas):4d}  "
              f"kern table {len(final):5d}  added {added}  e.g. "
              + " ".join(f"{p}:{k}->{n}" for p, k, n in sorted(examples, key=lambda e: e[1] - e[2])[:10]))
    return report


if __name__ == "__main__":
    main()
