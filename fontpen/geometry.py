"""Skeleton + pen geometry.

A glyph is a set of strokes. A stroke is a centerline (skeleton) through points;
a pen sweeps along it and produces the outline:

* the pen is an ellipse with width `wx` (thickness of vertical strokes) and
  height `wy` (thickness of horizontal strokes) -> built-in stroke contrast;
* each skeleton corner is rounded on the outer side with radius (rx, ry) and on
  the inner side with radius `ri`, using cubic handles of length k * radius
  (k = 0.552 is a circle, larger is squarer);
* every rounded corner always emits the same number of points, so the same
  skeleton compiled with different pens (weights) is point-compatible and can
  be interpolated as a variable font.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass
class PenSpec:
    wx: float          # thickness of vertical strokes
    wy: float          # thickness of horizontal strokes
    rx: float = 0.0    # outer corner radius along horizontal edges
    ry: float = 0.0    # outer corner radius along vertical edges
    ri: float = 0.0    # inner corner radius
    k: float = 0.552   # handle factor: 0.552 circle, ~0.7 squircle
    rt: float = 0.0    # radius of the corners of flat stroke ends (0 = sharp)


@dataclass
class Pt:
    x: float
    y: float
    sharp: bool = False   # mitred corner instead of rounded
    rxs: float = 1.0      # outer radius scale (x)
    rys: float = 1.0      # outer radius scale (y)
    t: float = 1.0        # pen width scale at this point (taper)
    curve: bool = False   # fill polygons: round this corner with the pen radii
    rxa: float | None = None   # absolute outer radius (x), overrides pen
    rya: float | None = None   # absolute outer radius (y), overrides pen
    ria: float | None = None   # absolute inner radius, overrides pen


@dataclass
class Stroke:
    pen: PenSpec
    pts: list
    closed: bool = False
    cap0: str = "b"       # b = butt, h = horizontal cut, v = vertical cut, r = round
    cap1: str = "b"
    fill: bool = False    # True: pts outline a filled polygon (no pen sweep)


@dataclass
class Contour:
    """start point + ops: ('l', p) or ('c', c1, c2, p); implicitly closed."""
    start: tuple
    ops: list = field(default_factory=list)

    def points(self):
        pts = [self.start]
        for op in self.ops:
            pts.extend(op[1:])
        return pts

    def area(self):
        p = self.points()
        return 0.5 * sum(p[i][0] * p[(i + 1) % len(p)][1] - p[(i + 1) % len(p)][0] * p[i][1]
                         for i in range(len(p)))

    def reversed(self):
        on = [self.start] + [op[-1] for op in self.ops]
        new_ops = []
        # walk segments backwards; segment i goes on[i] -> on[i+1]
        for i in range(len(self.ops) - 1, -1, -1):
            op = self.ops[i]
            if op[0] == "l":
                new_ops.append(("l", on[i]))
            else:
                new_ops.append(("c", op[2], op[1], on[i]))
        # new contour starts at last on-curve point
        return Contour(on[-1], new_ops)

    def draw(self, pen):
        pen.moveTo(self.start)
        for op in self.ops:
            if op[0] == "l":
                pen.lineTo(op[1])
            else:
                pen.curveTo(op[1], op[2], op[3])
        pen.closePath()


# --- small vector helpers -------------------------------------------------
def _sub(a, b): return (a[0] - b[0], a[1] - b[1])
def _add(a, b): return (a[0] + b[0], a[1] + b[1])
def _mul(a, s): return (a[0] * s, a[1] * s)
def _cross(a, b): return a[0] * b[1] - a[1] * b[0]
def _dot(a, b): return a[0] * b[0] + a[1] * b[1]
def _len(a): return math.hypot(a[0], a[1])


def _unit(a):
    l = _len(a)
    if l < 1e-9:
        raise ValueError("zero-length segment in skeleton")
    return (a[0] / l, a[1] / l)


def _ellipse_support(a, b, n):
    """Point on an ellipse (semi-axes a, b) farthest in direction n."""
    d = math.sqrt((a * n[0]) ** 2 + (b * n[1]) ** 2)
    return (a * a * n[0] / d, b * b * n[1] / d)


def _intersect(p, e, q, f):
    """Intersection of line p + s*e with q + u*f (None if parallel)."""
    den = _cross(e, f)
    if abs(den) < 1e-9:
        return None
    s = _cross(_sub(q, p), f) / den
    return _add(p, _mul(e, s))


# --- stroke -> contours --------------------------------------------------
def _side(stroke: Stroke, sigma: int):
    """Offset one side of the skeleton. Returns a list of vertex records."""
    P = stroke.pts
    n = len(P)
    a, b = stroke.pen.wx / 2.0, stroke.pen.wy / 2.0
    nseg = n if stroke.closed else n - 1
    lines = []  # (A, B, e, skeleton dir d)
    for i in range(nseg):
        p0, p1 = P[i], P[(i + 1) % n]
        d = _unit((p1.x - p0.x, p1.y - p0.y))
        nrm = (-d[1], d[0])
        off = _ellipse_support(a, b, nrm)
        A = (p0.x + sigma * p0.t * off[0], p0.y + sigma * p0.t * off[1])
        B = (p1.x + sigma * p1.t * off[0], p1.y + sigma * p1.t * off[1])
        lines.append((A, B, _unit(_sub(B, A)), d))

    verts = []  # dict(kind, base, ...)
    vidx = range(n) if stroke.closed else range(n)
    for j in vidx:
        if not stroke.closed and j == 0:
            A, B, e, d = lines[0]
            verts.append(dict(kind="cap", base=_cap(A, e, P[0], stroke.cap0)))
            continue
        if not stroke.closed and j == n - 1:
            A, B, e, d = lines[-1]
            verts.append(dict(kind="cap", base=_cap(B, e, P[-1], stroke.cap1)))
            continue
        lp = lines[(j - 1) % nseg]
        ln = lines[j % nseg]
        # collinear skeleton: a pass-through point. Decided on the skeleton
        # directions (same for every weight) so all masters get the same points.
        straight = abs(_cross(lp[3], ln[3])) < 1e-7 and _dot(lp[3], ln[3]) > 0
        M = None if straight else _intersect(lp[0], lp[2], ln[0], ln[2])
        if M is None:
            verts.append(dict(kind="pass", base=_mul(_add(lp[1], ln[0]), 0.5)))
            continue
        pt = P[j]
        if pt.sharp:
            verts.append(dict(kind="pt", base=M))
            continue
        turn = _cross(lp[3], ln[3])
        inner = sigma * turn > 0
        pen = stroke.pen
        sk_phi = math.acos(max(-1.0, min(1.0, _dot(lp[3], ln[3]))))
        if not inner and sk_phi > math.radians(105):
            # very sharp turn: a mitre would shoot far out, so join the two
            # offset lines around the skeleton point instead (same point count)
            T1, T2 = lp[1], ln[0]
            hw = _len(_sub(T1, (pt.x, pt.y)))
            kk = 0.9 * hw
            verts.append(dict(kind="join", base=M, T1=T1, C1=_add(T1, _mul(lp[2], kk)),
                              C2=_sub(T2, _mul(ln[2], kk)), T2=T2))
            continue
        if inner:
            rx = ry = pt.ria if pt.ria is not None else pen.ri
        else:
            rx = (pt.rxa if pt.rxa is not None else pen.rx) * pt.rxs
            ry = (pt.rya if pt.rya is not None else pen.ry) * pt.rys
        cosang = max(-1.0, min(1.0, _dot(lp[2], ln[2])))
        phi = math.acos(cosang)                      # turning angle
        f = min(math.tan(phi / 2.0), 4.0) if phi > 1e-6 else 0.0
        t1 = (abs(lp[2][0]) * rx + abs(lp[2][1]) * ry) * f
        t2 = (abs(ln[2][0]) * rx + abs(ln[2][1]) * ry) * f
        verts.append(dict(kind="corner", base=M, ein=lp[2], eout=ln[2], t1=t1, t2=t2, k=pen.k))

    _clamp(verts)
    return verts


def _clamp(verts):
    # clamp tangent lengths so neighbouring corners never overlap; collinear
    # pass-through points don't limit rounding, so walk over them
    m = len(verts)

    def reach(j, step):
        dist, k = 0.0, j
        while True:
            k2 = (k + step) % m
            dist += _len(_sub(verts[k2]["base"], verts[k]["base"]))
            if verts[k2]["kind"] != "pass" or k2 == j:
                return dist, verts[k2]["kind"]
            k = k2

    for j, v in enumerate(verts):
        if v["kind"] != "corner":
            continue
        avail_in, kind_in = reach(j, -1)
        avail_out, kind_out = reach(j, +1)
        # 0.49, not 0.5: two neighbouring corners never quite meet, so no outline
        # point coincides with the next one at some weights but not at others
        share_in = 0.49 if kind_in == "corner" else 0.95
        share_out = 0.49 if kind_out == "corner" else 0.95
        v["t1"] = max(0.5, min(v["t1"], avail_in * share_in))
        v["t2"] = max(0.5, min(v["t2"], avail_out * share_out))


def _cap(Q, e, P: Pt, mode):
    if mode == "h" and abs(e[1]) > 1e-6:
        return _add(Q, _mul(e, (P.y - Q[1]) / e[1]))
    if mode == "v" and abs(e[0]) > 1e-6:
        return _add(Q, _mul(e, (P.x - Q[0]) / e[0]))
    return Q


def _emit(verts):
    """Vertex records -> flat op list [('l', p) | ('c', c1, c2, p)]."""
    ops = []
    for v in verts:
        if v["kind"] == "join":
            ops.append(("l", v["T1"]))
            ops.append(("c", v["C1"], v["C2"], v["T2"]))
            continue
        if v["kind"] != "corner":
            ops.append(("l", v["base"]))
            continue
        M, ein, eout, t1, t2, k = v["base"], v["ein"], v["eout"], v["t1"], v["t2"], v["k"]
        T1 = _sub(M, _mul(ein, t1))
        T2 = _add(M, _mul(eout, t2))
        C1 = _add(T1, _mul(ein, k * t1))
        C2 = _sub(T2, _mul(eout, k * t2))
        ops.append(("l", T1))
        ops.append(("c", C1, C2, T2))
    return ops


def _orient(c: Contour, ccw: bool):
    return c if (c.area() > 0) == ccw else c.reversed()


def fill_contour(stroke: Stroke):
    """Filled polygon; corners marked :c or given a radius are rounded."""
    P, pen = stroke.pts, stroke.pen
    n = len(P)
    verts = []
    for j in range(n):
        a, b, c = P[j - 1], P[j], P[(j + 1) % n]
        ein = _unit((b.x - a.x, b.y - a.y))
        eout = _unit((c.x - b.x, c.y - b.y))
        rounded = b.curve or b.rxa is not None or b.rya is not None or b.rxs != 1 or b.rys != 1
        if not rounded or abs(_cross(ein, eout)) < 1e-9:
            verts.append(dict(kind="pt", base=(b.x, b.y)))
            continue
        rx = (b.rxa if b.rxa is not None else pen.rx) * b.rxs
        ry = (b.rya if b.rya is not None else pen.ry) * b.rys
        phi = math.acos(max(-1.0, min(1.0, _dot(ein, eout))))
        f = min(math.tan(phi / 2.0), 4.0)
        verts.append(dict(kind="corner", base=(b.x, b.y), ein=ein, eout=eout,
                          t1=(abs(ein[0]) * rx + abs(ein[1]) * ry) * f,
                          t2=(abs(eout[0]) * rx + abs(eout[1]) * ry) * f, k=pen.k))
    _clamp(verts)
    ops = _emit(verts)
    return _orient(Contour(ops[0][-1], ops[1:]), True)


def stroke_contours(stroke: Stroke):
    if stroke.fill:
        return [fill_contour(stroke)]
    left = _emit(_side(stroke, +1))
    right = _emit(_side(stroke, -1))
    if stroke.closed:
        cl = Contour(left[0][-1], left[1:])
        cr = Contour(right[0][-1], right[1:])
        outer, inner = (cl, cr) if abs(cl.area()) >= abs(cr.area()) else (cr, cl)
        return [_orient(outer, True), _orient(inner, False)]
    # open: left side forward, then right side backward
    rc = Contour(right[0][-1], right[1:]).reversed()
    P = stroke.pts
    d1 = _unit((P[-1].x - P[-2].x, P[-1].y - P[-2].y))
    d0 = _unit((P[0].x - P[1].x, P[0].y - P[1].y))
    start, lops, rops = left[0][-1], left[1:], list(rc.ops)
    rt = stroke.pen.rt
    soft1 = rt > 0 and stroke.cap1 != "r" and len(lops) and lops[-1][0] == "l" and rops and rops[0][0] == "l"
    soft0 = rt > 0 and stroke.cap0 != "r" and len(lops) and lops[0][0] == "l" and rops and rops[-1][0] == "l"
    if stroke.cap1 == "r":
        end1 = _round_cap(lops[-1][-1], rc.start, d1)
    elif soft1:
        # flat end with rounded corners: same extent as a butt end
        L, R = lops[-1][-1], rc.start
        r = _soft_radius(rt, L, R, P[-2], P[-1])
        a1, b2 = _sub(L, _mul(d1, r)), _sub(R, _mul(d1, r))
        lops = lops[:-1] + [("l", a1)]
        end1 = _soft_cap(a1, L, R, b2, d1, r)
    else:
        end1 = [("l", rc.start)]
    ops = lops + end1 + rops
    if stroke.cap0 == "r":
        last = rc.ops[-1][-1] if rc.ops else rc.start
        ops += _round_cap(last, left[0][-1], d0)
    elif soft0:
        L, R = left[0][-1], rops[-1][-1]
        r = _soft_radius(rt, L, R, P[1], P[0])
        a1, b2 = _sub(L, _mul(d0, r)), _sub(R, _mul(d0, r))
        ops[-1] = ("l", b2)
        ops += _soft_cap(b2, R, L, a1, d0, r)
        start = a1
    return [_orient(Contour(start, ops), True)]


def _soft_radius(rt, L, R, p_in, p_end):
    hw = _len(_sub(R, L)) / 2.0
    seg = _len((p_end.x - p_in.x, p_end.y - p_in.y))
    return max(0.0, min(rt, 0.98 * hw, 0.45 * seg))


def _soft_cap(a1, L, R, b2, d, r, k=0.5523):
    """From a1 (on one side, r before its end corner L) round the corner L, run along
    the end edge, round the corner R and arrive at b2 (r before R on the other side)."""
    e = _unit(_sub(R, L))
    a2, b1 = _add(L, _mul(e, r)), _sub(R, _mul(e, r))
    return [("c", _add(a1, _mul(d, k * r)), _sub(a2, _mul(e, k * r)), a2),
            ("l", b1),
            ("c", _add(b1, _mul(e, k * r)), _add(b2, _mul(d, k * r)), b2)]


def _round_cap(a, b, d, k=0.5523):
    """Two quarter arcs from a to b bulging out in direction d (constant point count)."""
    c = _mul(_add(a, b), 0.5)
    r = _sub(a, c)
    rl = _len(r)
    apex = _add(c, _mul(d, rl))
    return [("c", _add(a, _mul(d, k * rl)), _add(apex, _mul(r, k)), apex),
            ("c", _sub(apex, _mul(r, k)), _add(b, _mul(d, k * rl)), b)]
