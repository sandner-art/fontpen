"""Automatic kerning from glyph side profiles.

Model (one side = the right side of the left glyph or the left side of the
right glyph):

1. Gaps: for every row, the distance from the ink to the glyph's edge. Rows
   deeper than `depth` past the side's outermost point are clamped. Concavities
   with abrupt edges that have ink nearer the edge both above and below (the
   counter of c, the arms of E and З) read as part of the letter and are filled.
2. The spacing is trusted: each side's own shape is what its side bearing was
   set for, so a lone side never causes kerning by itself in its own zone.
3. Kerning then comes from two effects only:
   * zone change: a capital's side seen in the x-height zone next to lowercase
     (T, Г: the bar is out of reach, so the side looks more open);
   * facing openness: rows where both sides are open at once (L+T, T+A, Г+Д),
     weighted by `beta`.
   kern = -alpha * (zone_excess + beta * mean(min(open_left, open_right))).
4. Collisions are checked over the full glyph height (accents, descenders).
Lowercase followed by a capital is left unkerned (as the reference does).
"""
from __future__ import annotations

import unicodedata

import numpy as np
from fontTools.misc.transform import Transform
from fontTools.pens.freetypePen import FreeTypePen

from .outline import draw_glyph

Y0, Y1, ROW = -300, 1000, 4      # rows of 4 units from -300 to 1000


class Profile:
    def __init__(self, name, case, adv, left, right):
        self.name, self.case, self.adv = name, case, adv
        self.left, self.right = left, right      # per-row ink x (font units), nan if empty


def glyph_case(g):
    if not g.unicodes:
        return "cap"
    cat = unicodedata.category(chr(g.unicodes[0]))
    return "lc" if cat == "Ll" else "cap"


def profiles(design, master, glyphs=None):
    out = {}
    for g in design.glyphs:
        if glyphs is not None and g.name not in glyphs:
            continue
        if not g.unicodes or g.unicodes[0] == 0x20:
            continue
        comp = design.compile_glyph(g, master)
        adv = comp["advance"]
        pen = FreeTypePen(None)
        draw_glyph(comp, pen)
        width = int(adv + 400)
        rows = (Y1 - Y0) // ROW
        arr = pen.array(width=width, height=rows,
                        transform=Transform(1, 0, 0, 1 / ROW, 200, -Y0 / ROW), contain=False)
        ink = arr[::-1] > 0.35            # row 0 = bottom
        left = np.full(rows, np.nan)
        right = np.full(rows, np.nan)
        for r in np.where(ink.any(axis=1))[0]:
            xs = np.where(ink[r])[0]
            left[r] = xs[0] - 200
            right[r] = xs[-1] + 1 - 200
        out[g.name] = Profile(g.name, glyph_case(g), adv, left, right)
    return out


def _rows(y0, y1):
    return slice(int((y0 - Y0) // ROW), int((y1 - Y0) // ROW))


FILL = {"amount": 1.0, "mode": "or"}    # calibrated against Gemunu Libre's own kerning


def fill_steps(g, step=25.0):
    """Fill concavities that have ink nearer the edge above and below and with
    an abrupt edge (terminals, arms, the hood of a). Gradual V-shapes stay open."""
    n = len(g)
    if n < 3:
        return g
    below = np.concatenate([[np.inf], np.minimum.accumulate(g)[:-1]])
    above = np.concatenate([np.minimum.accumulate(g[::-1])[::-1][1:], [np.inf]])
    level = np.maximum(below, above)
    enclosed = np.isfinite(level) & (g > level + 1)
    out = g.copy()
    i = 0
    while i < n:
        if not enclosed[i]:
            i += 1
            continue
        j = i
        while j + 1 < n and enclosed[j + 1]:
            j += 1
        lo = g[i] - g[i - 1] if i > 0 else 0
        hi = g[j] - g[j + 1] if j + 1 < n else 0
        abrupt = (lo > step and hi > step) if FILL["mode"] == "and" else (lo > step or hi > step)
        if abrupt:
            a = FILL["amount"]
            out[i:j + 1] = g[i:j + 1] - a * (g[i:j + 1] - level[i:j + 1])
        i = j + 1
    return out


class Side:
    """One side of one glyph. The shape is analysed in the glyph's own zone
    (cap height or x-height) and then cropped to the zone a pair needs."""

    def __init__(self, prof, side, cap, xh, depth):
        g = (prof.adv - prof.right) if side == "right" else prof.left.copy()
        g = np.where(np.isfinite(g), g, 1e4)
        own_top = cap if prof.case == "cap" else xh
        own = fill_steps(g[_rows(0, own_top)])
        self.ext = float(np.min(own))
        self.case = prof.case
        self.raw = g
        clamped = np.minimum(own, self.ext + depth)
        n_xh = _rows(0, xh).stop - _rows(0, xh).start
        self.zone = {"cap": clamped, "xh": clamped[:n_xh]} if prof.case == "cap" else {"xh": clamped}
        self.open = {z: v - self.ext for z, v in self.zone.items()}


class Kerner:
    """kern = -alpha * (gamma * open(capital side within x-height)   [capital + lowercase]
                        + beta * mean(min(open_left, open_right)))   [facing openness]"""

    # defaults calibrated on Gemunu Libre's hand kerning (32 Latin letters, 3 weights):
    # correlation 0.51; LT -62/-70, TA -34/-37, AT -30/-30, To -30/-30, Ta -36/-30
    def __init__(self, profs, cap, xh, depth=160, alpha=0.5, beta=1.0, gamma=0.35, threshold=10,
                 min_gap=None, sv=81, ceiling=90):
        self.p, self.cap, self.xh = profs, cap, xh
        self.ceiling = ceiling
        self.alpha, self.beta, self.gamma, self.threshold = alpha, beta, gamma, threshold
        self.min_gap = min_gap if min_gap is not None else 0.35 * sv + 10
        self.sides = {}
        for n, pr in profs.items():
            self.sides[(n, "left")] = Side(pr, "left", cap, xh, depth)
            self.sides[(n, "right")] = Side(pr, "right", cap, xh, depth)

    def raw_value(self, a, b):
        ca, cb = self.p[a].case, self.p[b].case
        if ca == "lc" and cb == "cap":
            return 0.0
        zone = "cap" if (ca == "cap" and cb == "cap") else "xh"
        oa = self.sides[(a, "right")].open[zone]
        ob = self.sides[(b, "left")].open[zone]
        inter = float(np.mean(np.minimum(oa, ob)))
        zone_term = float(np.mean(oa)) if (ca == "cap" and cb == "lc") else 0.0
        v = -self.alpha * (self.gamma * zone_term + self.beta * inter)
        return -self.ceiling * np.tanh(-v / self.ceiling)      # soft ceiling for extreme pairs

    def pair(self, a, b):
        if isinstance(a, Profile):
            a, b = a.name, b.name
        k = self.raw_value(a, b)
        dist = self.sides[(a, "right")].raw + self.sides[(b, "left")].raw   # full height
        closest = float(np.min(dist))
        if k < 0 and closest < 5e3 and closest + k < self.min_gap:
            k = min(0.0, self.min_gap - closest)     # never tighten into a collision
        k = int(round(k / 2.0) * 2)
        return k if abs(k) >= self.threshold else 0


def side_signature(kerner, name, side):
    sd = kerner.sides[(name, side)]
    return sd.case, round(sd.ext), [sd.open[z] for z in sorted(sd.open)], sd.raw


def group_glyphs(kerners, side, tol=3.0):
    """Glyphs whose side behaves identically in every master share a class."""
    names = list(next(iter(kerners.values())).p.keys())
    groups = []
    for n in names:
        for grp in groups:
            rep = grp[0]
            same = True
            for k in kerners.values():
                c1, e1, o1, r1 = side_signature(k, n, side)
                c2, e2, o2, r2 = side_signature(k, rep, side)
                rr = np.minimum(r1, 2000) - np.minimum(r2, 2000)
                if (c1 != c2 or abs(e1 - e2) > tol or len(o1) != len(o2)
                        or any(np.max(np.abs(x - y)) > tol for x, y in zip(o1, o2))
                        or np.max(np.abs(rr)) > tol):
                    same = False
                    break
            if same:
                grp.append(n)
                break
        else:
            groups.append([n])
    return groups


def build_kerning(design, targets, group_masters):
    """-> (kern1 groups, kern2 groups, {target master: {(kern1, kern2): value}}).

    Classes come from `group_masters` (sides that match in every master share a
    class); values are computed for every master in `targets` from its own
    outlines. Class names are public.kern1.<first member> / public.kern2.<...>.
    """
    kerners = {}
    for m in set(targets) | set(group_masters):
        ns, _ = design.master_ns(m)
        kerners[m] = Kerner(profiles(design, m), ns["cap"], ns["xh"], sv=ns["sv"])
    gk = {m: kerners[m] for m in group_masters}
    right = group_glyphs(gk, "right")      # first glyph of a pair
    left = group_glyphs(gk, "left")        # second glyph of a pair
    g1 = {f"public.kern1.{grp[0]}": grp for grp in right}
    g2 = {f"public.kern2.{grp[0]}": grp for grp in left}
    values = {}
    for m in targets:
        k = kerners[m]
        vals = {}
        for n1, m1 in g1.items():
            for n2, m2 in g2.items():
                v = k.pair(m1[0], m2[0])
                if v:
                    vals[(n1, n2)] = v
        values[m] = vals
    return g1, g2, values


def flatten(g1, g2, vals):
    """Class kerning -> glyph-pair kerning (for the legacy kern table)."""
    out = {}
    for (n1, n2), v in vals.items():
        for a in g1[n1]:
            for b in g2[n2]:
                out[(a, b)] = v
    return out
