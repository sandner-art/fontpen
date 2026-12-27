"""Build CJK fallback fonts matched to Gemunu's weights and size.

usage: build_cjk.py LANG SOURCE_VF.ttf OUTDIR --family "Gemunu Game JP"
                    --map data/cjk_weight_map.json --axis-key mplus1_wght
                    [--kana designs/kana.fpn] [--weights 200,...,800] [--static]
                    [--fill DONOR_VF.ttf --fill-axis-key noto_wght]

LANG: JP (JIS X 0208), SC (GB2312), TC (Big5 level 1+2 or --tc-level1), KR
(all 11,172 Hangul syllables + KS X 1001 symbols). Every set also gets the CJK
punctuation block (U+3000–303F) and full-width forms (U+FF00–FFEF).

Per weight: instance the source at the mapped weight, subset, scale glyphs to
90% (ideographs centre on Gemunu's cap height), replace kana with the
engine-drawn kana (JP), fill characters the source lacks from a donor font
instanced at its own matched weight (--fill), set Gemunu-like vertical
metrics, rename. GPOS is
dropped (CJK text isn't kerned; TextMeshPro wouldn't read it anyway).
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from fontTools import subset
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.scaleUpem import scale_upem
from fontTools.varLib.instancer import instantiateVariableFont

NAMES = {200: "ExtraLight", 300: "Light", 400: "Regular", 500: "Medium",
         600: "SemiBold", 700: "Bold", 800: "ExtraBold"}


def dbcs(codec, rows, lead_base=0xA0, trail=range(0xA1, 0xFF)):
    out = set()
    for r in rows:
        for t in trail:
            try:
                ch = bytes([lead_base + r, t]).decode(codec)
            except Exception:
                continue
            if len(ch) == 1:
                out.add(ord(ch))
    return out


def charset(lang, tc_level1=False):
    base = set(range(0x3000, 0x3040)) | set(range(0xFF00, 0xFFF0))
    if lang == "JP":
        s = dbcs("euc_jp", range(1, 85))
        s |= set(range(0x3041, 0x3097)) | set(range(0x30A1, 0x3100)) | {0x309D, 0x309E}
    elif lang == "SC":
        s = dbcs("gb2312", range(1, 88))
    elif lang == "TC":
        s = set()
        leads = list(range(0xA1, 0xA4)) + list(range(0xA4, 0xC7)) + ([] if tc_level1 else list(range(0xC9, 0xFA)))
        for lead in leads:
            for t in list(range(0x40, 0x7F)) + list(range(0xA1, 0xFF)):
                try:
                    ch = bytes([lead, t]).decode("big5")
                except Exception:
                    continue
                if len(ch) == 1:
                    s.add(ord(ch))
    elif lang == "KR":
        s = dbcs("euc_kr", range(1, 13)) | set(range(0xAC00, 0xD7A4)) | set(range(0x3131, 0x318F))
    else:
        raise ValueError(lang)
    return s | base


def set_names(font, family, style, weight):
    name = font["name"]
    ps = f"{family.replace(' ', '')}-{style}"
    keep = [r for r in name.names if r.nameID not in (1, 2, 3, 4, 6, 16, 17, 21, 22, 25)]
    name.names = keep
    for nid, val in ((1, family if style in ("Regular", "Bold") else f"{family} {style}"),
                     (2, style if style in ("Regular", "Bold") else "Regular"),
                     (3, f"{ps};fontpen"), (4, f"{family} {style}"), (6, ps),
                     (16, family), (17, style)):
        name.setName(val, nid, 3, 1, 0x409)
    font["OS/2"].usWeightClass = weight
    # bold flags + one family per weight as FreeType/Unity sees it (no IDs 16/17)
    from fix_style_names import fix
    fix(font)


def gemunu_metrics(font):
    hhea, os2 = font["hhea"], font["OS/2"]
    hhea.ascent, hhea.descent, hhea.lineGap = 884, -200, 0
    os2.sTypoAscender, os2.sTypoDescender, os2.sTypoLineGap = 884, -200, 0
    os2.usWinAscent, os2.usWinDescent = max(os2.usWinAscent, 884), max(os2.usWinDescent, 200)


def replace_kana(font, design, master):
    from fontpen.outline import merged_path
    cmap = font.getBestCmap()
    glyf, hmtx = font["glyf"], font["hmtx"]
    n = 0
    for g in design.glyphs:
        if not g.name.startswith("kana"):
            continue
        cp = g.unicodes[0]
        if cp not in cmap:
            continue
        comp = design.compile_glyph(g, master)
        tt = TTGlyphPen(None)
        merged_path(comp).draw(Cu2QuPen(tt, max_err=1.0, reverse_direction=True))
        glyph = tt.glyph()
        glyph.recalcBounds(glyf)
        gname = cmap[cp]
        glyf[gname] = glyph
        hmtx[gname] = (900, getattr(glyph, "xMin", 0) if glyph.numberOfContours else 0)
        n += 1
    return n


def prepare(path, wght, chars, scale):
    """Instance (if wght), subset to chars, scale glyphs by `scale` keeping a 1000 upm."""
    font = TTFont(path)
    if wght is not None:
        font = instantiateVariableFont(font, {"wght": wght})
    opts = subset.Options()
    opts.layout_features = ["vert", "vrt2", "ccmp", "locl"]
    opts.drop_tables += ["GPOS", "DSIG", "STAT"]
    opts.hinting = False
    opts.name_IDs = ["*"]
    opts.name_languages = ["*"]
    opts.notdef_outline = True
    opts.glyph_names = False
    sub = subset.Subsetter(opts)
    sub.populate(unicodes=chars)
    sub.subset(font)
    upem = font["head"].unitsPerEm
    scale_upem(font, round(upem * scale))
    font["head"].unitsPerEm = upem
    if upem != 1000:
        scale_upem(font, 1000)
    return font


def fill_from(font, donor):
    """Copy glyphs for code points `font` lacks from `donor` (same upm and scale)."""
    cmap, dcmap, dgs = font.getBestCmap(), donor.getBestCmap(), donor.getGlyphSet()
    glyf, hmtx = font["glyf"], font["hmtx"]
    vmtx = font["vmtx"] if "vmtx" in font and "vmtx" in donor else None
    order = list(font.getGlyphOrder())
    added, mapping = {}, {}
    for cp, dname in sorted(dcmap.items()):
        if cp in cmap:
            continue
        if dname not in added:
            rec = DecomposingRecordingPen(dgs)
            dgs[dname].draw(rec)
            tt = TTGlyphPen(None)
            rec.replay(tt)
            g = tt.glyph()
            g.recalcBounds(glyf)
            name = f"fill{len(added):05d}"
            added[dname] = name
            order.append(name)
            glyf.glyphs[name] = g
            hmtx[name] = (donor["hmtx"][dname][0], g.xMin if g.numberOfContours else 0)
            if vmtx is not None:
                vmtx[name] = donor["vmtx"][dname]
        mapping[cp] = added[dname]
    font.setGlyphOrder(order)
    glyf.glyphOrder = order
    for t in font["cmap"].tables:
        if t.isUnicode():
            for cp, name in mapping.items():
                if cp <= 0xFFFF or t.format in (12, 13):
                    t.cmap[cp] = name
    return len(mapping)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("lang")
    ap.add_argument("source")
    ap.add_argument("outdir")
    ap.add_argument("--family", required=True)
    ap.add_argument("--map", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "cjk_weight_map.json"))
    ap.add_argument("--axis-key", default="noto_wght")
    ap.add_argument("--kana")
    ap.add_argument("--weights", default="200,300,400,500,600,700,800")
    ap.add_argument("--static", action="store_true", help="source is a single static font")
    ap.add_argument("--tc-level1", action="store_true")
    ap.add_argument("--fill", help="donor variable font for characters the source lacks")
    ap.add_argument("--fill-axis-key", default="noto_wght")
    ap.add_argument("--extra", help="text file with extra characters to include (e.g. GBK names)")
    ap.add_argument("--all", action="store_true", help="keep every character the source has")
    a = ap.parse_args()
    os.makedirs(a.outdir, exist_ok=True)
    wmap = json.load(open(a.map))
    scale = wmap["scale"]
    chars = charset(a.lang, a.tc_level1)
    set_label = {"JP": "JIS X 0208", "SC": "GB2312", "TC": "Big5 level 1" if a.tc_level1 else "Big5",
                 "KR": "all modern Hangul syllables + KS X 1001 symbols"}[a.lang]
    if a.extra:
        chars |= {ord(c) for c in open(a.extra, encoding="utf-8").read() if c.strip()}
        set_label += " + extra characters"
    if a.all:
        chars |= set(TTFont(a.source).getBestCmap())
        set_label = "all characters of the source"
    design = None
    if a.kana:
        from fontpen.dsl import Design
        design = Design.load(a.kana)
    weights = [int(x) for x in a.weights.split(",")]
    for w in weights:
        src_w = None if a.static else wmap["weights"][str(w)][a.axis_key]
        font = prepare(a.source, src_w, chars, scale)
        n_fill = 0
        if a.fill:
            missing = chars - set(font.getBestCmap())
            donor = prepare(a.fill, wmap["weights"][str(w)][a.fill_axis_key], missing, scale)
            n_fill = fill_from(font, donor)
        n_kana = 0
        if design is not None:
            master = design.add_instance(f"cjk{w}", w)
            n_kana = replace_kana(font, design, master)
        gemunu_metrics(font)
        style = NAMES.get(w, str(w))
        src_name = font["name"].getDebugName(16) or font["name"].getDebugName(1)
        notes = [f"Modified for games from {src_name}: subset to {set_label}, glyphs scaled to 90% and "
                 f"weight-matched to Gemunu Libre {w}, vertical metrics set to Gemunu Libre's."]
        copyrights = [font["name"].getDebugName(0)]
        if n_fill:
            donor_name = donor["name"].getDebugName(16) or donor["name"].getDebugName(1)
            notes.append(f"{n_fill} characters missing from {src_name} taken from {donor_name}.")
            copyrights.append(donor["name"].getDebugName(0))
        if n_kana:
            notes.append(f"Kana ({n_kana}) redrawn in Gemunu style with fontpen from centerlines of "
                         f"{src_name}'s kana (draft, pending native-reader review).")
        set_names(font, a.family, style, w)
        font["name"].setName("; ".join(c for c in copyrights if c), 0, 3, 1, 0x409)
        font["name"].setName(" ".join(notes), 10, 3, 1, 0x409)
        font["name"].removeNames(nameID=0, platformID=1)
        font["name"].removeNames(nameID=10, platformID=1)
        out = os.path.join(a.outdir, f"{a.family.replace(' ', '')}-{style}.ttf")
        font.save(out)
        cmap = font.getBestCmap()
        print(f"{os.path.basename(out):30s} source wght {src_w if src_w else '-'}  chars {len(cmap):6d} "
              f"(set {len(chars)}; {n_fill} from donor)  kana replaced {n_kana:3d}  {os.path.getsize(out) / 1e6:5.1f} MB")


if __name__ == "__main__":
    main()
