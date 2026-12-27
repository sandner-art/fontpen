"""Outline helpers for adding accented letters to an existing TrueType font.

A shape is a list of contours; a contour is a list of (x, y, on_curve) points,
exactly as TrueType stores them (quadratic). Shapes come from existing glyphs,
from the fontpen pen engine (cubic, converted with cu2qu) or from transforms of
other shapes.

embolden_xy() is the trick that keeps marks in the font's weight when they are
made smaller or flatter: scale first (strokes get thinner), then push every
edge outwards again by the lost thickness, separately in x and y. It moves the
control points along the corner bisectors (like FreeType's synthetic bold), so
the point structure and curve quality of the original drawing stay intact.
"""
import math

import numpy as np
import pathops
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.freetypePen import FreeTypePen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.misc.transform import Transform
from scipy import ndimage


def from_glyph(font, name):
    glyf = font["glyf"]
    g = glyf[name]
    if g.numberOfContours == 0:
        return []
    coords, ends, flags = g.getCoordinates(glyf)
    out, start = [], 0
    for e in ends:
        out.append([(float(coords[i][0]), float(coords[i][1]), bool(flags[i] & 1)) for i in range(start, e + 1)])
        start = e + 1
    return out


def draw(shape, pen):
    for c in shape:
        n = len(c)
        if n == 0:
            continue
        # start on an on-curve point (or an implied midpoint)
        k = next((i for i, p in enumerate(c) if p[2]), None)
        if k is None:
            pen.qCurveTo(*[(p[0], p[1]) for p in c], None)
            pen.closePath()
            continue
        pts = c[k:] + c[:k]
        pen.moveTo(pts[0][:2])
        offs = []
        for p in pts[1:] + [pts[0]]:
            if p[2]:
                if offs:
                    pen.qCurveTo(*offs, p[:2])
                    offs = []
                else:
                    pen.lineTo(p[:2])
            else:
                offs.append(p[:2])
        pen.closePath()


def bounds(shape):
    b = BoundsPen(None)
    draw(shape, b)
    return b.bounds


def transform(shape, a=1, b=0, c=0, d=1, e=0, f=0):
    return [[(a * x + c * y + e, b * x + d * y + f, on) for x, y, on in cn] for cn in shape]


def move(shape, dx, dy):
    return transform(shape, e=dx, f=dy)


def scale(shape, sx, sy=None, ox=0.0, oy=0.0):
    sy = sx if sy is None else sy
    return transform(shape, a=sx, d=sy, e=ox - sx * ox, f=oy - sy * oy)


def _area(c):
    return 0.5 * sum(c[i][0] * c[(i + 1) % len(c)][1] - c[(i + 1) % len(c)][0] * c[i][1] for i in range(len(c)))


def _inside(pt, c):
    x, y = pt
    ins = False
    n = len(c)
    for i in range(n):
        x1, y1 = c[i][:2]
        x2, y2 = c[(i + 1) % n][:2]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            ins = not ins
    return ins


def embolden_xy(shape, ex, ey):
    """Thicken vertical strokes by ex and horizontal strokes by ey (both sides
    move out by half). Negative values thin."""
    out = []
    for ci, c in enumerate(shape):
        n = len(c)
        depth = sum(_inside(c[0][:2], o) for oi, o in enumerate(shape) if oi != ci)
        sign = 1.0 if _area(c) > 0 else -1.0
        if depth % 2:
            sign = -sign            # a hole: "outwards" is into the hole
        new = []
        for i in range(n):
            p = c[i]
            j = (i - 1) % n
            while j != i and math.hypot(c[j][0] - p[0], c[j][1] - p[1]) < 1e-6:
                j = (j - 1) % n
            k = (i + 1) % n
            while k != i and math.hypot(c[k][0] - p[0], c[k][1] - p[1]) < 1e-6:
                k = (k + 1) % n
            ein = (p[0] - c[j][0], p[1] - c[j][1])
            eout = (c[k][0] - p[0], c[k][1] - p[1])
            li, lo = math.hypot(*ein), math.hypot(*eout)
            if li < 1e-9 or lo < 1e-9:
                new.append(p)
                continue
            ein = (ein[0] / li, ein[1] / li)
            eout = (eout[0] / lo, eout[1] / lo)
            # outward normal of a CCW contour: right of the direction of travel
            n1 = (sign * ein[1], -sign * ein[0])
            n2 = (sign * eout[1], -sign * eout[0])
            dot = n1[0] * n2[0] + n1[1] * n2[1]
            m = (n1[0] + n2[0], n1[1] + n2[1])
            if 1 + dot < 1e-3:
                d = n1
            else:
                d = (m[0] / (1 + dot), m[1] / (1 + dot))
                L = math.hypot(*d)
                if L > 2.5:
                    d = (d[0] * 2.5 / L, d[1] * 2.5 / L)
            new.append((p[0] + d[0] * ex / 2.0, p[1] + d[1] * ey / 2.0, p[2]))
        out.append(new)
    return out


def from_pathops(path, max_err=0.6):
    """pathops (cubic) -> quadratic shape."""
    tt = TTGlyphPen(None)
    path.draw(Cu2QuPen(tt, max_err=max_err, reverse_direction=False))
    g = tt.glyph()
    if g.numberOfContours <= 0:
        return []
    coords, ends, flags = g.coordinates, g.endPtsOfContours, g.flags
    out, start = [], 0
    for e in ends:
        out.append([(float(coords[i][0]), float(coords[i][1]), bool(flags[i] & 1)) for i in range(start, e + 1)])
        start = e + 1
    return out


def union(*shapes):
    """Union of shapes (each shape on its own keeps its own holes)."""
    result = None
    for s in shapes:
        p = pathops.Path()
        draw(s, p.getPen())
        p.simplify(fix_winding=True, keep_starting_points=False)
        result = p if result is None else pathops.op(result, p, pathops.PathOp.UNION, fix_winding=True)
    return from_pathops(result)


def orient(shape, ccw=True):
    """Outer contours counter-clockwise (as in Gemunu Libre), holes the other way."""
    out = []
    for ci, c in enumerate(shape):
        depth = sum(_inside(c[0][:2], o) for oi, o in enumerate(shape) if oi != ci)
        want = ccw if depth % 2 == 0 else not ccw
        out.append(c if (_area(c) > 0) == want else list(reversed(c)))
    return out


def to_glyph(shape):
    tt = TTGlyphPen(None)
    draw([[(round(x), round(y), on) for x, y, on in c] for c in shape], tt)
    return tt.glyph()


def raster(shape, x0, y0, w, h, px=1.0):
    """Coverage bitmap (rows from the top) of the box x0..x0+w, y0..y0+h."""
    pen = FreeTypePen(None)
    draw(shape, pen)
    arr = pen.array(width=int(w * px), height=int(h * px),
                    transform=Transform(px, 0, 0, px, -x0 * px, -y0 * px), contain=False)
    return arr > 0.4


def min_distance(a, b, pad=60.0):
    """Smallest distance between the ink of shapes a and b (0 if they touch)."""
    ba, bb = bounds(a), bounds(b)
    if not ba or not bb:
        return 1e9
    x0 = min(ba[0], bb[0]) - pad
    y0 = min(ba[1], bb[1]) - pad
    w = max(ba[2], bb[2]) + pad - x0
    h = max(ba[3], bb[3]) + pad - y0
    ra = raster(a, x0, y0, w, h)
    rb = raster(b, x0, y0, w, h)
    if (ra & rb).any():
        return 0.0
    dist = ndimage.distance_transform_edt(~ra)
    return float(dist[rb].min()) if rb.any() else 1e9


class DistField:
    """Distance (font units) from the ink of a fixed shape, for fast spacing
    tests of another shape moved around it."""

    def __init__(self, shape, pad=400.0):
        b = bounds(shape)
        self.x0, self.y0 = b[0] - pad, b[1] - pad
        self.w, self.h = b[2] - b[0] + 2 * pad, b[3] - b[1] + 2 * pad
        ink = raster(shape, self.x0, self.y0, self.w, self.h)
        self.dist = ndimage.distance_transform_edt(~ink)

    def min_dist(self, other):
        r = raster(other, self.x0, self.y0, self.w, self.h)
        if not r.any():
            return 1e9
        return float(self.dist[r].min())
