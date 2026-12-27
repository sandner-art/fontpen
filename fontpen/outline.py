"""Turn compiled glyphs into outlines: raw (overlapping, interpolation-safe) or
merged (overlaps removed, cuts applied) for static fonts and proofs."""
from __future__ import annotations

import pathops
from fontTools.pens.transformPen import TransformPen

from .geometry import stroke_contours


def raw_contours(compiled):
    out = []
    for s in compiled["strokes"]:
        out.extend(stroke_contours(s))
    return out


def merged_path(compiled):
    path = pathops.Path()
    for c in raw_contours(compiled):
        c.draw(path.getPen())
    path.simplify(fix_winding=True, keep_starting_points=False)
    for poly in compiled["cuts"]:
        cut = pathops.Path()
        pen = cut.getPen()
        pen.moveTo(poly[0])
        for p in poly[1:]:
            pen.lineTo(p)
        pen.closePath()
        path = pathops.op(path, cut, pathops.PathOp.DIFFERENCE, fix_winding=True)
    return path


def draw_glyph(compiled, pen, merged=True):
    """Draw at font position (shifted by lsb)."""
    tp = TransformPen(pen, (1, 0, 0, 1, compiled["lsb"], 0))
    if merged:
        merged_path(compiled).draw(tp)
    else:
        for c in raw_contours(compiled):
            c.draw(tp)
