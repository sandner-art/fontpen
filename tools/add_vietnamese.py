"""Add complete Vietnamese to Gemunu Libre Game (or any font that has the
basic Latin vowels, acute, grave, tilde, circumflex, breve and dot accent),
in the same file.

    python tools/add_vietnamese.py IN.ttf OUT.ttf [--proof proof.png]

What it adds (134 precomposed letters, combining marks, the dong sign):
  * three new marks drawn with the fontpen pen engine in the font's own style:
    hook above (a small version of the font's own question mark: bar, rounded
    corner, diagonal, stub), horn (an extension of the letter's top stroke
    that turns up with the font's rounded corner) and dot below (the font's
    own square dot accent, under the baseline)
  * stacked marks the Vietnamese way: acute, grave and hook to the right of the
    circumflex, tilde above it, tone marks above the breve. Stacked tone marks
    are a little smaller, then thickened back (embolden_xy) so their strokes
    keep the weight of the original marks. Capitals with two marks are
    compressed (lower start, flatter circumflex or breve, smaller tone mark)
    until they fit under the font's ascender line, so line spacing does not
    change.
  * every mark position is measured from the font's own accented letters
    (where its circumflex, acute, grave and tilde sit on each vowel)
  * kerning: each new letter takes over the pairs of its base letter, with a
    collision guard over the full glyph height (marks included), written to
    GPOS and to the legacy `kern` table
  * combining marks U+0300 0301 0302 0303 0306 0309 031B 0323 as zero-width
    glyphs for unnormalised text (they land roughly over the previous letter;
    normalise text to NFC so every Vietnamese letter is a single character)
  * U+20AB dong sign: the font's đ with a bar under the baseline
"""
import argparse
import math
import os
import sys
import unicodedata

import numpy as np
import pathops
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from fontpen.geometry import PenSpec, Pt, Stroke, stroke_contours  # noqa: E402
import vn_shapes as S  # noqa: E402

CIRC, BREVE, HORN = "̂", "̆", "̛"
GRAVE, ACUTE, TILDE, HOOK, DOT = "̀", "́", "̃", "̉", "̣"
VOWEL_MARKS = (CIRC, BREVE, HORN)
TONES = (GRAVE, ACUTE, TILDE, HOOK)

VIET = "".join(dict.fromkeys(
    "ĂÂĐÊÔƠƯăâđêôơư" + "".join(chr(c) for c in range(0x1EA0, 0x1EFA))
    + "ÀÁÃÈÉÌÍÒÓÕÙÚÝàáãèéìíòóõùúýĨĩŨũ"))
COMBINING = {0x0300: "gravecomb", 0x0301: "acutecomb", 0x0302: "circumflexcomb", 0x0303: "tildecomb",
             0x0306: "brevecomb", 0x0309: "hookabovecomb", 0x031B: "horncomb", 0x0323: "dotbelowcomb"}
MARK_GLYPH = {GRAVE: "grave", ACUTE: "acute", TILDE: "tilde", HOOK: "hookabove", CIRC: "circumflex",
              BREVE: "breve", DOT: "dotbelow"}
SHORT = {GRAVE: "grave", ACUTE: "acute", TILDE: "tilde", HOOK: "hook", CIRC: "circumflex", BREVE: "breve"}


def engine(strokes):
    path = pathops.Path()
    for s in strokes:
        for c in stroke_contours(s):
            c.draw(path.getPen())
    path.simplify(fix_winding=True, keep_starting_points=False)
    return S.orient(S.from_pathops(path))


class Builder:
    def __init__(self, font, ascent_limit=None, horn_style="top"):
        self.f = font
        self.glyf = font["glyf"]
        self.hmtx = font["hmtx"]
        self.cmap = font.getBestCmap()
        self.order = list(font.getGlyphOrder())
        self.names = set(self.order)
        self.horn_style = horn_style
        self.limit = ascent_limit or font["hhea"].ascent
        self.measure()

    # ------------------------------------------------------------ measuring
    def g(self, ch):
        return self.cmap[ord(ch)]

    def shape(self, name):
        return S.from_glyph(self.f, name)

    def comp(self, name, mark):
        g = self.glyf[name] if name in self.glyf else None
        if g is None or not g.isComposite():
            return None
        for c in g.components:
            if c.glyphName == mark:
                return c.x, c.y
        return None

    def centre(self, name):
        b = S.bounds(self.shape(name))
        return (b[0] + b[2]) / 2.0

    def measure(self):
        br = self.shape("breve")
        b = S.bounds(br)
        pts = br[0]
        self.T = abs(pts[1][0] - pts[0][0])              # mark stroke (vertical parts)
        self.Tb = self._vthick(br, (b[0] + b[2]) / 2)   # breve bottom
        ac = S.bounds(self.shape("acute"))
        self.acute_h = ac[3] - ac[1]
        self.mark_y = ac[1]                              # bottom of marks over lowercase
        self.xh = S.bounds(self.shape(self.g("x")))[3]
        self.cap = S.bounds(self.shape(self.g("H")))[3]
        self.case_dy = self.comp(self.g("Á"), "acute")[1]
        lb = S.bounds(self.shape(self.g("l")))
        self.sv = lb[2] - lb[0]                          # letter stem
        ob = S.bounds(self.shape(self.g("o")))
        self.sh = self._vthick(self.shape(self.g("o")), (ob[0] + ob[2]) / 2, top=True)
        # anchors: where the font centres its circumflex over each base
        c_circ = self.centre("circumflex")
        marks = {"acute": None, "grave": None, "tilde": None, "dieresis": None, "breve": None,
                 "macron": None, "ring": None, "dotaccent": None}
        deltas = {m: [] for m in marks}
        anchors = {}
        for base in "aeiouyAEIOUYcnszgCNSZG":
            bn = self.g(base) if base != "i" else "dotlessi"
            for name in self.order:
                g = self.glyf[name]
                if not g.isComposite() or g.components[0].glyphName != bn:
                    continue
                for c in g.components[1:]:
                    if c.glyphName == "circumflex":
                        anchors[bn] = c.x + c_circ
        for name in self.order:
            g = self.glyf[name]
            if not g.isComposite() or g.components[0].glyphName not in anchors:
                continue
            a = anchors[g.components[0].glyphName]
            for c in g.components[1:]:
                if c.glyphName in deltas:
                    deltas[c.glyphName].append(c.x + self.centre(c.glyphName) - a)
        self.delta = {m: float(np.median(v)) for m, v in deltas.items() if v}
        self.delta["circumflex"] = 0.0
        for name in self.order:               # bases without a circumflex form (y, Y)
            g = self.glyf[name]
            if not g.isComposite():
                continue
            bn = g.components[0].glyphName
            if bn in anchors:
                continue
            for c in g.components[1:]:
                if c.glyphName in self.delta and c.glyphName != "dotaccent":
                    anchors[bn] = c.x + self.centre(c.glyphName) - self.delta[c.glyphName]
                    break
        self.anchors = anchors
        db = S.bounds(self.shape("dotaccent"))
        self.dot_w, self.dot_h = db[2] - db[0], db[3] - db[1]
        self.gap = 0.30 * self.T + 5           # between stacked marks
        self.cluster_log = []
        self.penalty = 12.0
        self.gap_dot = 0.45 * self.T + 18      # baseline to dot below

    def _vthick(self, shape, x, top=False):
        b = S.bounds(shape)
        r = S.raster(shape, b[0] - 10, b[1] - 10, b[2] - b[0] + 20, b[3] - b[1] + 20)
        col = r[:, int(x - b[0] + 10)]
        ys = np.where(col)[0]
        if not len(ys):
            return self.T
        # first run from the top
        runs = np.split(ys, np.where(np.diff(ys) > 1)[0] + 1)
        run = runs[0] if top else runs[-1]
        return float(len(run))

    # ------------------------------------------------------------ new marks
    def hook(self, H):
        """Hook above: the font's question mark in miniature."""
        T = 0.80 * self.T
        Th = 0.75 * self.T
        W = 0.55 * H + T
        r = 0.8 * T
        pen = PenSpec(wx=T, wy=Th, rx=r, ry=r, ri=0.10 * T, k=0.70)
        xs = 0.38 * W
        pts = [Pt(0, H - Th / 2), Pt(W - T / 2, H - Th / 2), Pt(W - T / 2, 0.55 * H),
               Pt(xs, 0.28 * H, rxs=0.6, rys=0.6), Pt(xs, 0)]
        return engine([Stroke(pen, pts, cap0="b", cap1="b")])

    def hook_native(self):
        h = self.hook(1.05 * self.acute_h)
        return S.move(h, 0, self.mark_y)

    def dot_native(self):
        d = self.shape("dotaccent")
        b = S.bounds(d)
        return S.move(d, 0, -self.gap_dot - b[3])

    def horn_shape(self, base_name, cap):
        """Horn: the letter's top-right corner grows a short arm that turns up
        with the font's rounded corner (style "top"), or a diagonal flick
        from the shoulder (style "flick")."""
        sh = self.shape(base_name)
        b = S.bounds(sh)
        top = self.cap if cap else self.xh
        wx, wy = 0.82 * self.sv, 0.82 * self.sh
        xr = b[2]
        rise = (0.12 if cap else 0.15) * top
        r = 0.9 * wx
        pen = PenSpec(wx=wx, wy=wy, rx=r, ry=r, ri=0.12 * wx, k=0.70)
        if self.horn_style == "top":
            x1 = xr + 0.30 * wx + wx / 2
            ya = top - wy / 2
            pts = [Pt(xr - 0.9 * self.sv, ya), Pt(x1, ya), Pt(x1, top + rise)]
            return engine([Stroke(pen, pts, cap0="b", cap1="b")])
        if self.horn_style == "low":
            x1 = xr + 0.15 * wx + wx / 2
            ya = top - 0.16 * self.xh
            pts = [Pt(xr - 0.6 * self.sv, ya), Pt(x1, ya, rxs=0.8, rys=0.8), Pt(x1, top + 0.8 * rise)]
            return engine([Stroke(pen, pts, cap0="b", cap1="b")])
        x0, y0 = xr - 0.5 * self.sv, top - 0.22 * self.xh
        pts = [Pt(x0, y0), Pt(xr + 0.55 * wx, top + rise)]
        return engine([Stroke(PenSpec(wx=wx, wy=wy), pts, cap0="b", cap1="h")])

    # ------------------------------------------------------------ clusters
    def tone(self, mark, s=1.0):
        """A tone mark at scale s, strokes thickened back to full weight."""
        if mark == HOOK:
            return self.hook(1.05 * self.acute_h * s)
        sh = self.shape(MARK_GLYPH[mark])
        if s == 1.0:
            return sh
        sx = sy = s
        if mark == TILDE:
            sx, sy = min(1.0, s + 0.06), s * 0.92
        b = S.bounds(sh)
        out = S.scale(sh, sx, sy, (b[0] + b[2]) / 2, b[1])
        tv = self._vthick(sh, (b[0] + b[2]) / 2)
        return S.embolden_xy(out, (1 - sx) * self.T, (1 - sy) * (tv if mark == TILDE else self.T))

    def vowel(self, mark, fv=1.0):
        sh = self.shape(MARK_GLYPH[mark])
        if fv == 1.0:
            return sh
        b = S.bounds(sh)
        tv = self._vthick(sh, b[0] + 0.3 * (b[2] - b[0])) if mark == CIRC else self.Tb
        out = S.scale(sh, 1.0, fv, 0, b[1])
        return S.embolden_xy(out, 0, (1 - fv) * tv * (0.6 if mark == CIRC else 1.0))

    @staticmethod
    def place(shape, cx=None, x0=None, y0=None, anchor="centre"):
        b = S.bounds(shape)
        dx = dy = 0.0
        if cx is not None:
            dx = cx - (b[0] + b[2]) / 2
        if x0 is not None:
            dx = x0 - b[0]
        if y0 is not None:
            dy = y0 - b[1]
        return S.move(shape, dx, dy)

    def tone_cx(self, mark, shape):
        """x of a tone mark's bbox centre relative to the anchor."""
        if mark == HOOK:
            b = S.bounds(shape)
            return 0.10 * (b[2] - b[0])
        return self.delta.get(MARK_GLYPH[mark], 0.0)

    def cluster(self, vowel, tone, cap):
        """Vowel mark + tone mark around anchor x = 0, at their final height.
        Candidates go from "as drawn" to "compressed"; the first one whose top
        stays under the ascender line wins (or the lowest one)."""
        T = self.T
        y_nat = self.mark_y + (self.case_dy if cap else 0)
        base_top = self.cap if cap else self.xh
        y_low = base_top + max(0.55 * (y_nat - base_top), 0.25 * T + 8)
        cands = []
        for start in (y_nat, (y_nat + y_low) / 2, y_low):
            for fv in (1.0, 0.9, 0.8, 0.72, 0.64):
                for s in (0.86, 0.8, 0.74, 0.68, 0.62):
                    for gf in (1.0, 0.8):
                        cost = 1.2 * (y_nat - start) / T + 5 * (1 - fv) + 7 * (0.86 - s) + 1.5 * (1 - gf)
                        cands.append((cost, start, fv, s, gf))
        cands.sort()
        # score = how much the marks were changed + a penalty for every unit above the
        # ascender line; candidates come cheapest first, so stop once cost alone loses
        best = None
        cache = {}
        for cost, start, fv, s, gf in cands:
            if best is not None and cost >= best[0]:
                break
            sh = self._cluster(vowel, tone, start, fv, s, gf, cache)
            top = S.bounds(sh)[3]
            score = cost + self.penalty * max(0.0, top - self.limit) / T
            if best is None or score < best[0]:
                best = (score, sh, top, (start, fv, s, gf))
        self.cluster_log.append((SHORT[vowel] + "+" + SHORT[tone] + (" caps" if cap else ""), round(best[2]),
                                 tuple(round(v, 2) for v in best[3])))
        return best[1]

    def _cluster(self, vowel, tone, y0, fv, s, gf, cache):
        key_v = (vowel, fv, tone in (ACUTE, GRAVE, HOOK) and vowel == CIRC)
        if key_v not in cache:
            vm = self.vowel(vowel, fv)
            if key_v[2]:
                # the circumflex gets a little narrower when a tone mark sits beside it
                b = S.bounds(vm)
                vm = S.embolden_xy(S.scale(vm, 0.88, 1.0, (b[0] + b[2]) / 2, 0), 0.12 * self.T, 0)
            cache[key_v] = vm
        v = self.place(cache[key_v], cx=self.delta.get(MARK_GLYPH[vowel], 0.0), y0=y0)
        key_t = (tone, s)
        if key_t not in cache:
            cache[key_t] = self.tone(tone, s)
        t = cache[key_t]
        gap = self.gap * gf
        vb = S.bounds(v)
        field = S.DistField(v)
        if vowel == CIRC and tone in (ACUTE, GRAVE, HOOK):
            # beside the circumflex, on the right, starting at 45% of its height
            ty = vb[1] + 0.45 * (vb[3] - vb[1])
            tw = S.bounds(t)[2] - S.bounds(t)[0]
            lo, hi = vb[2] - tw, vb[2] + gap + 5
            for _ in range(9):
                mid = (lo + hi) / 2
                if field.min_dist(self.place(t, x0=mid, y0=ty)) >= gap:
                    hi = mid
                else:
                    lo = mid
            tt = self.place(t, x0=hi, y0=ty)
            return S.move(v + tt, -0.26 * tw, 0)
        # above: centred, as low as the gap allows
        tb = S.bounds(t)
        if tone in (ACUTE, GRAVE):
            bot = [p for c in t for p in c if p[1] < tb[1] + 1.5]
            bx = (min(p[0] for p in bot) + max(p[0] for p in bot)) / 2
            cx = (vb[0] + vb[2]) / 2 + (tb[0] + tb[2]) / 2 - bx + (0.1 * self.T if tone == GRAVE else 0)
        else:
            cx = (vb[0] + vb[2]) / 2 + (0.10 * (tb[2] - tb[0]) if tone == HOOK else 0)
        lo, hi = vb[1], vb[3] + gap + 5
        for _ in range(9):
            mid = (lo + hi) / 2
            if field.min_dist(self.place(t, cx=cx, y0=mid)) >= gap:
                hi = mid
            else:
                lo = mid
        return v + self.place(t, cx=cx, y0=hi)

    # ------------------------------------------------------------ glyph table
    def add(self, name, shape_or_comps, adv, unicode=None):
        if isinstance(shape_or_comps, list) and shape_or_comps and isinstance(shape_or_comps[0], GlyphComponent):
            g = Glyph()
            g.numberOfContours = -1
            g.components = shape_or_comps
            g.recalcBounds(self.glyf)
            lsb = g.xMin
        else:
            g = S.to_glyph(S.orient(shape_or_comps))
            g.recalcBounds(self.glyf)
            lsb = g.xMin if g.numberOfContours else 0
        if name not in self.names:
            self.order.append(name)
            self.names.add(name)
        self.glyf.glyphs[name] = g
        self.glyf.glyphOrder = self.order
        self.f.setGlyphOrder(self.order)
        self.hmtx[name] = (int(round(adv)), lsb)
        if unicode is not None:
            for t in self.f["cmap"].tables:
                if t.isUnicode():
                    t.cmap[unicode] = name
            self.cmap[unicode] = name
        return name

    @staticmethod
    def component(name, x, y):
        c = GlyphComponent()
        c.glyphName = name
        c.x, c.y = int(round(x)), int(round(y))
        c.flags = 0x4   # ROUND_XY_TO_GRID
        return c

    # ------------------------------------------------------------ build
    def build(self):
        T = self.T
        new = {}
        # spacing new marks (unencoded), drawn at lowercase height like the font's own marks
        hk = self.hook_native()
        hb = S.bounds(hk)
        self.add("hookabove", S.move(hk, 40 - hb[0], 0), hb[2] - hb[0] + 80)
        dt = self.dot_native()
        db = S.bounds(dt)
        self.add("dotbelow", S.move(dt, 40 - db[0], 0), db[2] - db[0] + 80)
        cluster_cache = {}

        def anchor(bn):
            return self.anchors[bn]

        def bottom_anchor(bn):
            sh = self.shape(bn)
            b = S.bounds(sh)
            r = S.raster(sh, b[0], 0, b[2] - b[0] + 1, 0.25 * self.xh)
            cols = np.where(r.any(axis=0))[0]
            return b[0] + (cols[0] + cols[-1] + 1) / 2.0

        # a narrower tilde for the narrow i (the font's tilde is wider than ı itself)
        td = self.shape("tilde")
        tb = S.bounds(td)
        narrow = S.embolden_xy(S.scale(td, 0.78, 1.0, (tb[0] + tb[2]) / 2, 0), 0.22 * self.T, 0)
        nb = S.bounds(narrow)
        self.add("tilde.narrow", S.move(narrow, tb[0] - nb[0], 0), self.hmtx["tilde"][0] - (tb[2] - tb[0]) + (nb[2] - nb[0]))

        def mark_comp(mark, bn, cap):
            """Component for a single top mark over base bn."""
            mg = MARK_GLYPH[mark]
            if mark == TILDE and bn in ("dotlessi", self.g("I")):
                c = self.centre("tilde.narrow")
                return self.component("tilde.narrow", anchor(bn) + self.delta.get("tilde", 0.0) - c,
                                      self.case_dy if cap else 0)
            c = self.centre(mg)
            dx = anchor(bn) + (self.tone_cx(mark, self.shape(mg)) if mark == HOOK else self.delta.get(mg, 0.0)) - c
            return self.component(mg, dx, self.case_dy if cap else 0)

        def dot_comp(bn, base_shape=None):
            x = bottom_anchor(bn)
            return self.component("dotbelow", x - self.centre("dotbelow"), 0)

        # horn letters as single outlines
        horn_names = {}
        for ch, nm in (("O", "Ohorn"), ("o", "ohorn"), ("U", "Uhorn"), ("u", "uhorn")):
            bn = self.g(ch)
            cap = ch.isupper()
            base = self.shape(bn)
            horn = self.horn_shape(bn, cap)
            sh = S.union(base, horn)
            adv0, lsb0 = self.hmtx[bn]
            b0 = S.bounds(base)
            rsb0 = adv0 - b0[2]
            hr = S.bounds(horn)[2]
            adv = max(adv0, hr + 0.55 * rsb0)
            self.add(nm, sh, adv, unicode=ord("ƠơƯư"["OoUu".index(ch)]))
            self.anchors[nm] = self.anchors[bn]
            horn_names[ch] = nm
            new[nm] = bn

        for ch in VIET:
            cp = ord(ch)
            if cp in self.cmap:
                continue
            d = unicodedata.normalize("NFD", ch)
            base_ch, marks = d[0], d[1:]
            if base_ch not in "aeiouyAEIOUY":
                continue
            cap = base_ch.isupper()
            vowel = next((m for m in marks if m in VOWEL_MARKS), None)
            tone = next((m for m in marks if m in TONES), None)
            dot = DOT in marks
            if vowel == HORN:
                bn = horn_names[base_ch]
            elif base_ch == "i" and tone:
                bn = "dotlessi"
            else:
                bn = self.g(base_ch)
            comps = [self.component(bn, 0, 0)]
            kb = self.g(base_ch)
            if vowel in (CIRC, BREVE) and tone:
                key = (vowel, tone, cap)
                if key not in cluster_cache:
                    sh = self.cluster(vowel, tone, cap)
                    cname = f"{SHORT[vowel]}_{SHORT[tone]}.vn" + (".case" if cap else "")
                    b = S.bounds(sh)
                    self.add(cname, sh, 0)
                    cluster_cache[key] = cname
                comps.append(self.component(cluster_cache[key], anchor(bn), 0))
            elif vowel in (CIRC, BREVE):
                mg = MARK_GLYPH[vowel]
                dx = anchor(bn) + self.delta.get(mg, 0.0) - self.centre(mg)
                comps.append(self.component(mg, dx, self.case_dy if cap else 0))
            elif tone:
                comps.append(mark_comp(tone, bn, cap))
            if dot:
                if base_ch == "y":
                    comps[0] = self.component(self.y_dot_base(), 0, 0)
                else:
                    comps.append(dot_comp(bn if vowel != HORN else self.g(base_ch)))
            name = f"uni{cp:04X}"
            self.add(name, comps, self.hmtx[bn][0], unicode=cp)
            new[name] = kb if vowel != HORN else horn_names[base_ch]
        self.new = new
        self.add_combining()
        self.add_dong()
        return new

    def y_dot_base(self):
        """ỵ: the tail of y is shortened and a slightly smaller dot sits under
        the bowl, left of it (there is no room between bowl and tail in the
        heavier weights, so every weight does the same)."""
        if "y.dotbelow" in self.names:
            return "y.dotbelow"
        yn = self.g("y")
        sh = self.shape(yn)
        b = S.bounds(sh)
        r = S.raster(sh, b[0], self.xh / 2, b[2] - b[0] + 1, 1)
        cols = np.where(r.any(axis=0))[0]
        runs = np.split(cols, np.where(np.diff(cols) > 1)[0] + 1)
        lstem = (b[0] + runs[0][0], b[0] + runs[0][-1] + 1)
        rstem = (b[0] + runs[-1][0], b[0] + runs[-1][-1] + 1)
        s = 0.78
        x = (lstem[0] + lstem[1]) / 2 + 0.1 * (rstem[0] - lstem[1])
        cut = min(x + s * self.dot_w / 2 + 0.7 * self.T, rstem[0] - 0.2 * self.sv)
        out = [[(max(px, cut) if py < -0.08 * self.xh and px < cut else px, py, on) for px, py, on in c] for c in sh]
        dot = S.scale(self.shape("dotaccent"), s, s)
        db = S.bounds(dot)
        dot = S.move(dot, x - (db[0] + db[2]) / 2, -0.5 * self.gap_dot - 8 - db[3])
        self.add("y.dotbelow", out + dot, self.hmtx[yn][0])
        return "y.dotbelow"

    def add_combining(self):
        on = self.g("o")
        adv_o = self.hmtx[on][0]
        a = self.anchors[on] - adv_o          # anchor of a preceding o, seen from after it
        for cp, nm in COMBINING.items():
            if cp in self.cmap:
                continue
            ch = chr(cp)
            if ch == HORN:
                horn = self.horn_shape(on, False)
                sh = S.move(horn, -adv_o, 0)
                self.add(nm, sh, 0, unicode=cp)
                continue
            mg = MARK_GLYPH[ch]
            if ch == DOT:
                x = self.anchors[on] - adv_o - self.centre(mg)
                comps = [self.component(mg, x, 0)]
            else:
                d = self.tone_cx(ch, self.shape(mg)) if ch == HOOK else self.delta.get(mg, 0.0)
                comps = [self.component(mg, a + d - self.centre(mg), 0)]
            self.add(nm, comps, 0, unicode=cp)

    def add_dong(self):
        name = add_dong(self.f)
        if name:
            self.order = list(self.f.getGlyphOrder())
            self.names = set(self.order)
            self.cmap = self.f.getBestCmap()


def add_dong(font, name="dong"):
    """U+20AB dong sign: the font's own đ with a bar under the baseline (bar as
    thick as 90% of the hyphen, from the bowl's left edge to the stem's right edge)."""
    cmap = font.getBestCmap()
    if 0x20AB in cmap or ord("đ") not in cmap:
        return None
    dn = cmap[ord("đ")]
    sh = S.from_glyph(font, dn)
    b = S.bounds(sh)
    xh = S.bounds(S.from_glyph(font, cmap[ord("x")]))[3]
    hyph = S.from_glyph(font, cmap[ord("-")])
    hy = S.bounds(hyph)
    r = S.raster(sh, b[0], xh * 0.5, b[2] - b[0] + 1, 1)
    cols = np.where(r.any(axis=0))[0]
    x0, x1 = b[0] + cols[0], b[0] + cols[-1] + 1
    # the font's own hyphen, stretched in the middle so its ends keep their shape
    hc = (hy[0] + hy[2]) / 2
    grow = (x1 - x0) - (hy[2] - hy[0])
    bar = [[(px - grow / 2 if px < hc else px + grow / 2, py, on) for px, py, on in c] for c in hyph]
    bb = S.bounds(bar)
    bar = S.move(bar, x0 - bb[0], -0.12 * xh - bb[3])
    g = S.to_glyph(S.orient(sh + bar))
    glyf = font["glyf"]
    g.recalcBounds(glyf)
    order = list(font.getGlyphOrder())
    order.append(name)
    glyf.glyphs[name] = g
    glyf.glyphOrder = order
    font.setGlyphOrder(order)
    font["hmtx"][name] = (font["hmtx"][dn][0], g.xMin)
    for t in font["cmap"].tables:
        if t.isUnicode():
            t.cmap[0x20AB] = name
    if "GDEF" in font and font["GDEF"].table.GlyphClassDef:
        font["GDEF"].table.GlyphClassDef.classDefs[name] = 1
    return name


LATIN = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
PUNCT = "0123456789.,:;!?«»„“”‘’‚'\"()[]{}-–—…/*&"


def kerning(font, new, combining=()):
    """New letters take over the kerning of their base letter on each side;
    a collision guard over the full height (marks included) loosens any pair
    that would bring ink closer than the clearance, and adds small positive
    pairs where a new letter collides with a neighbour even without kerning
    (TextMeshPro applies them; legacy Text has no kerning at all)."""
    from game_kern import profiles, add_gpos_lookup, kern_table, ROW, Y0
    hmtx = font["hmtx"]
    cmap = font.getBestCmap()
    old = {}
    if "kern" in font:
        for st in font["kern"].kernTables:
            for p, v in st.kernTable.items():
                old[p] = old.get(p, 0) + v

    def root(g):
        while g in new:
            g = new[g]
        return g
    deriv = {}
    for g in new:
        deriv.setdefault(root(g), []).append(g)
    pairs = {}
    for (L, R), v in old.items():
        if L not in deriv and R not in deriv:
            continue
        for a in [L] + deriv.get(L, []):
            for b in [R] + deriv.get(R, []):
                if (a, b) != (L, R):
                    pairs[(a, b)] = v
    partners = {cmap[ord(c)] for c in LATIN + PUNCT + VIET if ord(c) in cmap} | set(new)
    partners -= set(combining)
    prof = profiles(font, sorted(partners))
    lg = cmap[ord("l")]
    gl = prof[lg]
    mid = int((300 - Y0) // ROW)
    stem = (hmtx[lg][0] - gl[1][mid]) - gl[0][mid]
    clear = max(12.0, 0.2 * stem)
    newset = set(new)
    fixed = loosened = 0
    out = {}
    plist = sorted(partners)
    R_ = {g: np.where(np.isfinite(prof[g][1]), prof[g][1], 1e4) for g in plist}
    L_ = {g: np.where(np.isfinite(prof[g][0]), prof[g][0], 1e4) for g in plist}
    for a in plist:
        for b in plist:
            if a not in newset and b not in newset:
                continue
            v = pairs.get((a, b), 0)
            gap = float(np.min(R_[a] + L_[b])) + v
            if gap < clear:
                nv = int(v + np.ceil((clear - gap) / 2.0) * 2)
                if v < 0:
                    nv = min(0, nv) if gap + (min(0, nv) - v) >= clear or nv <= 0 else nv
                if nv != v:
                    if v == 0:
                        fixed += 1
                    else:
                        loosened += 1
                v = nv
            if v:
                out[(a, b)] = v
    # pairs with glyphs outside the partner set (e.g. Cyrillic) keep the analogy value
    for p, v in pairs.items():
        if p not in out and (p[0] not in partners or p[1] not in partners):
            out[p] = v
    add_gpos_lookup(font, out)
    merged = dict(old)
    merged.update(out)
    font["kern"] = kern_table({p: v for p, v in merged.items() if v})
    return len(out), fixed, loosened, len(merged)


def finish(font, builder, note):
    if "GDEF" in font and font["GDEF"].table.GlyphClassDef:
        cd = font["GDEF"].table.GlyphClassDef.classDefs
        for g in builder.new:
            cd[g] = 1
        for g in COMBINING.values():
            if g in builder.names:
                cd[g] = 3
    os2 = font["OS/2"]
    os2.recalcUnicodeRanges(font)
    os2.ulCodePageRange1 |= 1 << 8          # 1258 Vietnamese
    name = font["name"]
    desc = name.getDebugName(10) or ""
    if note not in desc:
        name.setName((desc + " " if desc else "") + note, 10, 3, 1, 0x409)


def proof(font_path, out_png, size=110):
    from fontTools.pens.freetypePen import FreeTypePen
    from fontTools.pens.recordingPen import DecomposingRecordingPen
    from fontTools.pens.transformPen import TransformPen
    from fontTools.misc.transform import Transform
    from PIL import Image
    f = TTFont(font_path)
    cmap, gs = f.getBestCmap(), f.getGlyphSet()
    asc, desc = f["hhea"].ascent, f["hhea"].descent
    lines = ["AÀÁẢÃẠ ĂẰẮẲẴẶ ÂẦẤẨẪẬ ĐĐ", "EÈÉẺẼẸ ÊỀẾỂỄỆ IÌÍỈĨỊ YỲÝỶỸỴ",
             "OÒÓỎÕỌ ÔỒỐỔỖỘ ƠỜỚỞỠỢ", "UÙÚỦŨỤ ƯỪỨỬỮỰ ₫",
             "aàáảãạ ăằắẳẵặ âầấẩẫậ đ", "eèéẻẽẹ êềếểễệ iìíỉĩị yỳýỷỹỵ",
             "oòóỏõọ ôồốổỗộ ơờớởỡợ", "uùúủũụ ưừứửữự",
             "Người Việt — Tiếng Việt: hội đồng, đường, trường",
             "THỬ NGHIỆM: ĐƯỜNG, NGƯỜI, VIỆT, NHỮNG"]
    rows = []
    sc = size / 1000.0
    lh = int((asc - desc + 160) * sc) + 6
    for line in lines:
        pen = FreeTypePen(None)
        x = 0.0
        for ch in line:
            if ord(ch) not in cmap:
                x += 300
                continue
            gname = cmap[ord(ch)]
            rec = DecomposingRecordingPen(gs)
            gs[gname].draw(rec)
            rec.replay(TransformPen(pen, (1, 0, 0, 1, x, 0)))
            x += gs[gname].width
        arr = pen.array(width=int(x * sc) + 10, height=lh, transform=Transform(sc, 0, 0, sc, 5, -desc * sc + 3), contain=False)
        img = Image.fromarray((255 - np.clip(arr, 0, 1) * 235).astype("uint8")).convert("RGB")
        px = img.load()
        yb = lh - 1 - int(-desc * sc + 3)
        ya = lh - 1 - int((asc - desc) * sc + 3)
        for xx in range(img.width):
            for yy, col in ((yb, (120, 170, 255)), (max(ya, 0), (255, 140, 140))):
                if px[xx, yy] == (255, 255, 255):
                    px[xx, yy] = col
        rows.append(img)
    W = max(r.width for r in rows)
    out = Image.new("RGB", (W, sum(r.height for r in rows)), "white")
    y = 0
    for r in rows:
        out.paste(r, (0, y))
        y += r.height
    out.save(out_png)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("inp")
    ap.add_argument("out")
    ap.add_argument("--proof")
    ap.add_argument("--horn", default="top")
    ap.add_argument("--note", default="Vietnamese added with fontpen (hook above, horn and dot below drawn in the font's style), SIL OFL 1.1.")
    a = ap.parse_args()
    f = TTFont(a.inp)
    from legacy_space import sync_use_my_metrics
    synced = sync_use_my_metrics(f)
    b = Builder(f, horn_style=a.horn)
    new = b.build()
    combining = [g for g in COMBINING.values() if g in b.names]
    # legacy Text has no kerning: marks must not reach into the neighbour's space
    import io
    from legacy_space import widen_for_pairs
    bio = io.BytesIO()
    f.save(bio)
    f = TTFont(io.BytesIO(bio.getvalue()))
    widened = widen_for_pairs(f, set(new), margin=0.5 * max(12.0, 0.2 * b.sv))
    kn, fixed, loosened, total = kerning(f, {g: base for g, base in new.items()}, combining)
    finish(f, b, a.note)
    f.save(a.out)
    tops = {k: v for k, v, _ in b.cluster_log}
    if synced:
        print(f"{os.path.basename(a.out)}: hmtx synced with USE_MY_METRICS for {len(synced)} composites")
    print(f"{os.path.basename(a.out)}: +{len(new)} letters, T={round(b.T)}, highest stacked capital {max(tops.values())} "
          f"(ascender {b.limit}); widened for kerning-free text: {' '.join(f'{g}{v}' for g, v in sorted(widened.items())) or 'none'}; "
          f"kerning +{kn} pairs ({fixed} collision fixes, {loosened} loosened), kern table {total}")
    if a.proof:
        proof(a.out, a.proof)


if __name__ == "__main__":
    main()
