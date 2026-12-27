"""Build fonts from a .fpn design with fontmake.

usage: build.py DESIGN.fpn OUTDIR [--family "Family Name"] [--default Regular]

* Static TTFs (what Unity's TextMeshPro font assets are built from): every weight
  is compiled directly from the design — master numbers are interpolated, then the
  glyphs are generated, overlaps removed and cuts applied. No outline
  interpolation, so no compatibility constraints.
* Variable TTF (wght axis): masters built from the overlapping strokes in `vf`
  mode. Every stroke emits the same points at every weight, so the masters are
  point-compatible by construction.
* Kerning: automatic, class-based (fontpen.kerning). Each static weight gets
  values computed from its own outlines, written as GPOS kerning and, for
  FreeType-based engines such as Unity's TextMeshPro, as a legacy `kern` table.
"""
import argparse
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import ufoLib2
from fontTools.designspaceLib import (DesignSpaceDocument, AxisDescriptor,
                                      SourceDescriptor, InstanceDescriptor)

from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables._k_e_r_n import KernTable_format_0

from fontpen.dsl import Design
from fontpen.kerning import build_kerning, flatten
from fontpen.outline import draw_glyph

INSTANCES = [(200, "ExtraLight"), (300, "Light"), (400, "Regular"), (500, "Medium"),
             (600, "SemiBold"), (700, "Bold"), (800, "ExtraBold")]


def add_kerning(ufo, g1, g2, vals):
    for name, members in {**g1, **g2}.items():
        ufo.groups[name] = list(members)
    for pair, v in vals.items():
        ufo.kerning[pair] = v


def add_legacy_kern(ttf_path, design, pairs):
    """Glyph-pair kerning as a format-0 `kern` table (read by FreeType)."""
    font = TTFont(ttf_path)
    cmap = font.getBestCmap()
    uni = {g.name: g.unicodes[0] for g in design.glyphs if g.unicodes}
    table = {}
    for (a, b), v in pairs.items():
        if a in uni and b in uni and uni[a] in cmap and uni[b] in cmap:
            table[(cmap[uni[a]], cmap[uni[b]])] = int(v)
    kern = newTable("kern")
    kern.version = 0
    sub = KernTable_format_0()
    sub.version, sub.format, sub.coverage, sub.tupleIndex = 0, 0, 1, 0
    sub.kernTable = table
    kern.kernTables = [sub]
    font["kern"] = kern
    font.save(ttf_path)
    return len(table)


def make_ufo(design, master, family, style, mode):
    ns, _ = design.master_ns(master)
    ufo = ufoLib2.Font()
    info = ufo.info
    info.familyName = family
    info.styleName = style
    info.unitsPerEm = 1000
    info.ascender, info.descender = 880, -220
    info.capHeight, info.xHeight = int(ns["cap"]), int(ns["xh"])
    info.openTypeHheaAscender, info.openTypeHheaDescender = 880, -220
    info.openTypeOS2TypoAscender, info.openTypeOS2TypoDescender = 880, -220
    info.openTypeOS2TypoLineGap = 0
    info.openTypeOS2WinAscent, info.openTypeOS2WinDescent = 900, 250
    info.openTypeOS2WeightClass = int(round(ns["wght"]))
    info.versionMajor, info.versionMinor = 0, 1
    info.copyright = "Copyright 2026 sandner-art. Generated with fontpen (skeleton + pen)."
    info.openTypeNameDesigner = "sandner-art"
    info.openTypeNameManufacturer = "sandner-art"
    info.openTypeNameManufacturerURL = "https://github.com/sandner-art/fontpen"

    nd = ufo.newGlyph(".notdef")
    nd.width = 500
    pen = nd.getPen()
    for (x0, y0, x1, y1), rev in (((50, 0, 450, 700), False), ((100, 50, 400, 650), True)):
        pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        pts = pts[::-1] if rev else pts
        pen.moveTo(pts[0])
        for q in pts[1:]:
            pen.lineTo(q)
        pen.closePath()

    order = [".notdef"]
    for g in design.glyphs:
        comp = design.compile_glyph(g, master, mode=mode)
        glyph = ufo.newGlyph(g.name)
        glyph.width = round(comp["advance"])
        glyph.unicodes = list(g.unicodes)
        if g.base and not g.body and not g.metrics:
            # pure twin (e.g. Cyrillic А = Latin A): store as a component
            glyph.getPen().addComponent(g.base, (1, 0, 0, 1, 0, 0))
        else:
            draw_glyph(comp, glyph.getPen(), merged=(mode == "static"))
        order.append(g.name)
    ufo.glyphOrder = order
    return ufo


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("design")
    ap.add_argument("outdir")
    ap.add_argument("--family", default="Squarish Sans Proto")
    ap.add_argument("--default", default="Regular")
    a = ap.parse_args()

    design = Design.load(a.design)
    fam = a.family.replace(" ", "")
    src = os.path.join(a.outdir, "sources")
    fonts = os.path.join(a.outdir, "fonts")
    shutil.rmtree(a.outdir, ignore_errors=True)
    os.makedirs(os.path.join(src, "static"))
    os.makedirs(os.path.join(src, "vf"))

    # ---- static weights, each generated directly
    wvals = {m: design.master_ns(m)[0]["wght"] for m in design.master_names()}
    lo, hi = min(wvals.values()), max(wvals.values())
    styles = {}
    for wv, style in INSTANCES:
        if lo <= wv <= hi:
            styles[style] = design.add_instance(style, wv)

    # ---- kerning: classes from the real masters, values for every weight
    masters = list(wvals)
    g1, g2, kvals = build_kerning(design, masters + list(styles.values()), masters)
    print(f"kerning: {len(g1)} left / {len(g2)} right classes, "
          + ", ".join(f"{st} {len(kvals[v])}" for st, v in styles.items()) + " class pairs")

    static_ufos = []
    for style, vname in styles.items():
        ufo = make_ufo(design, vname, a.family, style, "static")
        add_kerning(ufo, g1, g2, kvals[vname])
        path = os.path.join(src, "static", f"{fam}-{style}.ufo")
        ufo.save(path, overwrite=True)
        static_ufos.append(path)
    subprocess.run(["fontmake", "-u", *static_ufos, "-o", "ttf",
                    "--output-dir", os.path.join(fonts, "static")], check=True)
    for style, vname in styles.items():
        ttf = os.path.join(fonts, "static", f"{fam}-{style}.ttf")
        n = add_legacy_kern(ttf, design, flatten(g1, g2, kvals[vname]))
        print(f"{os.path.basename(ttf)}: legacy kern table with {n} pairs")

    # ---- variable font from compatible overlapping masters
    ds = DesignSpaceDocument()
    axis = AxisDescriptor()
    axis.tag, axis.name = "wght", "Weight"
    axis.minimum, axis.maximum, axis.default = lo, hi, wvals[a.default]
    ds.addAxis(axis)
    for m, wv in wvals.items():
        ufo = make_ufo(design, m, a.family, m, "vf")
        add_kerning(ufo, g1, g2, kvals[m])
        path = os.path.join(src, "vf", f"{fam}-{m}.ufo")
        ufo.save(path, overwrite=True)
        sd = SourceDescriptor()
        sd.path, sd.filename = path, os.path.basename(path)
        sd.familyName, sd.styleName = a.family, m
        sd.location = {"Weight": wv}
        sd.copyInfo = (m == a.default)
        ds.addSource(sd)
    for wv, style in INSTANCES:
        if lo <= wv <= hi:
            inst = InstanceDescriptor()
            inst.familyName, inst.styleName = a.family, style
            inst.location = {"Weight": wv}
            ds.addInstance(inst)
    ds_path = os.path.join(src, "vf", f"{fam}.designspace")
    ds.write(ds_path)
    subprocess.run(["fontmake", "-m", ds_path, "-o", "variable", "--keep-overlaps",
                    "--output-dir", os.path.join(fonts, "variable")], check=True)


if __name__ == "__main__":
    main()
