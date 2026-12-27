"""Parser and evaluator for .fpn design files (skeleton + pen glyph definitions).

File format (one statement per line, '#' starts a comment):

    param   cap=635 xh=490 ...            global constants (expressions allowed)
    master  NAME wght=400 sv=81 sh=71     one line per master / weight
    derive  dj=13-0.055*sv ...            values computed per master from master values
    pen     NAME wx=sv wy=sh rx=.. ry=.. ri=.. k=..
                                          pen formulas, evaluated per master; later
                                          keys may use earlier ones (wx, wy)
    part    NAME p1 p2 ...                reusable block; body lines follow
    glyph   NAME U+0048 [U+...] w=EXPR lsb=EXPR rsb=EXPR [base=OTHER]
                                          base=: start from another glyph's metrics
                                          and body (twins, accented letters)
      let    name=EXPR ...                local helper values
      stroke PEN [key=EXPR ...] x,y[:mods] x,y ...   open stroke
      closed PEN [key=EXPR ...] x,y ...               closed stroke
      fill   PEN x,y[:mods] ...           filled polygon; corners sharp unless :c
                                          (pen radii) or a radius modifier is given
      cut    x,y x,y x,y ...              polygon removed from the ink
      use    PART p1=EXPR p2=EXPR ...     insert a part (a pen name can be passed
                                          as a parameter and used as a pen inside)

Any body line can be limited to one build mode with a suffix: `stroke@static`,
`use@vf` ... `static` is the default mode (overlaps removed, cuts applied; each
weight compiled on its own). `vf` builds variable-font masters from overlapping
strokes, which are point-compatible by construction; cuts are ignored there, so
details that need cuts get a cut-free `@vf` variant.

Inside a glyph, x = 0 is the left edge of the ink and W is the ink width.
Expressions see: params, master values, derived values, W, lets, every pen as
NAME.wx etc., and inside a stroke its own pen as bare wx, wy, rx, ry, ri, k.

Stroke options: wx= wy= rx= ry= ri= k= rt= (override the pen; rt = corner radius of flat ends), cap0=b|h|v|r, cap1=b|h|v|r (r = round end).
Point modifiers: :s (sharp corner)  :c (round this fill corner)  :rx1.6 / :ry0.8 / :r1.2 (outer radius scale)
                 :rx=EXPR / :ry=EXPR (absolute outer radius)  :ri=EXPR (inner radius)
                 :t0.3 / :t=EXPR (pen width scale at this point)
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from types import SimpleNamespace

from .geometry import PenSpec, Pt, Stroke

SAFE = {"min": min, "max": max, "abs": abs, "round": round, "sqrt": math.sqrt,
        "sin": lambda d: math.sin(math.radians(d)), "cos": lambda d: math.cos(math.radians(d))}
OPT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
BODY = ("stroke", "closed", "fill", "cut", "let", "use")


def ev(expr, ns):
    try:
        return float(eval(expr, {"__builtins__": {}}, {**SAFE, **ns}))
    except Exception as exc:
        raise ValueError(f"cannot evaluate '{expr}': {exc}") from None


def split_top(s, sep):
    out, depth, cur = [], 0, ""
    for ch in s:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        if ch == sep and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    return out


def kv(tokens):
    d = {}
    for t in tokens:
        k, v = t.split("=", 1)
        d[k] = v
    return d


@dataclass
class GlyphDef:
    name: str
    unicodes: list
    metrics: dict
    body: list = field(default_factory=list)   # (kind, tokens, lineno, mode)
    base: str | None = None                    # inherit metrics + body from this glyph

    @property
    def unicode(self):
        return self.unicodes[0] if self.unicodes else None


@dataclass
class PartDef:
    name: str
    params: list
    body: list = field(default_factory=list)


@dataclass
class Design:
    params: dict = field(default_factory=dict)
    masters: list = field(default_factory=list)     # (name, {k: expr})
    derives: list = field(default_factory=list)     # (k, expr)
    pens: dict = field(default_factory=dict)        # name -> [(k, expr)]
    parts: dict = field(default_factory=dict)
    glyphs: list = field(default_factory=list)

    @classmethod
    def load(cls, path, _into=None, _depth=0):
        """`include other.fpn` pulls in another design first; later param, master,
        derive and pen lines override it, and a later glyph replaces one of the
        same name. A variant of a design can therefore be a handful of lines."""
        import os
        d = _into if _into is not None else cls()
        cur = None
        with open(path, encoding="utf-8") as fh:
            for lineno, raw in enumerate(fh, 1):
                line = raw.split("#", 1)[0].strip()
                if not line:
                    continue
                tok = line.split()
                head, rest = tok[0], tok[1:]
                mode = None
                if "@" in head:
                    head, mode = head.split("@", 1)
                    if mode not in ("static", "vf"):
                        raise ValueError(f"line {lineno}: unknown mode '@{mode}'")
                if head == "include":
                    if _depth > 4:
                        raise ValueError(f"line {lineno}: includes nested too deeply")
                    cls.load(os.path.join(os.path.dirname(path), rest[0]), d, _depth + 1)
                    cur = None
                elif head == "param":
                    d.params.update(kv(rest)); cur = None
                elif head == "master":
                    d.masters = [(m, v) for m, v in d.masters if m != rest[0]]
                    d.masters.append((rest[0], kv(rest[1:]))); cur = None
                elif head == "derive":
                    d.derives.extend(tuple(t.split("=", 1)) for t in rest); cur = None
                elif head == "pen":
                    d.pens[rest[0]] = [tuple(t.split("=", 1)) for t in rest[1:]]; cur = None
                elif head == "metrics":
                    # metrics NAME w=.. lsb=.. rsb=..: new metrics for an existing glyph
                    tgt = next((x for x in d.glyphs if x.name == rest[0]), None)
                    if tgt is None:
                        raise ValueError(f"line {lineno}: metrics for unknown glyph '{rest[0]}'")
                    tgt.metrics.update(kv(rest[1:])); cur = None
                elif head == "part":
                    cur = PartDef(rest[0], rest[1:])
                    d.parts[cur.name] = cur
                elif head == "glyph":
                    unis, mt, base = [], {}, None
                    for t in rest[1:]:
                        if t.upper().startswith("U+"):
                            unis.append(int(t[2:], 16))
                        else:
                            k, v = t.split("=", 1)
                            if k == "base":
                                base = v
                            else:
                                mt[k] = v
                    cur = GlyphDef(rest[0], unis, mt, base=base)
                    d.glyphs = [x for x in d.glyphs if x.name != cur.name]
                    d.glyphs.append(cur)
                elif head in BODY:
                    if cur is None:
                        raise ValueError(f"line {lineno}: '{head}' outside a glyph or part")
                    cur.body.append((head, rest, lineno, mode))
                else:
                    raise ValueError(f"line {lineno}: unknown statement '{head}'")
        return d

    def master_names(self):
        return [m for m, _ in self.masters if not m.startswith("@")]

    def add_instance(self, name, wght):
        """Add a virtual master at axis value `wght` by interpolating the numbers of
        the real masters (piecewise linear). Returns its name."""
        real = []
        for m, vals in self.masters:
            if m.startswith("@"):
                continue
            ns = {}
            for k, v in self.params.items():
                ns[k] = ev(v, ns)
            mv = {}
            for k, v in vals.items():
                mv[k] = ev(v, {**ns, **mv})
            real.append(mv)
        real.sort(key=lambda d: d["wght"])
        lo = max([d for d in real if d["wght"] <= wght], key=lambda d: d["wght"], default=real[0])
        hi = min([d for d in real if d["wght"] >= wght], key=lambda d: d["wght"], default=real[-1])
        f = 0.0 if hi["wght"] == lo["wght"] else (wght - lo["wght"]) / (hi["wght"] - lo["wght"])
        vals = {k: repr(lo[k] + f * (hi[k] - lo[k])) for k in lo}
        vname = "@" + name
        self.masters = [(m, v) for m, v in self.masters if m != vname] + [(vname, vals)]
        return vname

    def master_ns(self, master_name):
        ns = {}
        for k, v in self.params.items():
            ns[k] = ev(v, ns)
        for k, v in dict(self.masters)[master_name].items():
            ns[k] = ev(v, ns)
        for k, v in self.derives:
            ns[k] = ev(v, ns)
        pens = {}
        for pname, items in self.pens.items():
            vals = {}
            for k, v in items:
                vals[k] = ev(v, {**ns, **vals})
            pens[pname] = vals
            ns[pname] = SimpleNamespace(**vals)
        return ns, pens

    def glyph(self, name):
        for g in self.glyphs:
            if g.name == name:
                return g
        raise KeyError(f"no glyph named '{name}'")

    def resolve(self, g: GlyphDef):
        """Follow `base=` links -> (metrics, body). The base's body runs first,
        so a glyph can add marks or parts on top of another glyph."""
        chain, cur, seen = [], g, set()
        while cur is not None:
            if cur.name in seen:
                raise ValueError(f"glyph {g.name}: base cycle")
            seen.add(cur.name)
            chain.append(cur)
            cur = self.glyph(cur.base) if cur.base else None
        metrics, body = {}, []
        for c in reversed(chain):
            metrics.update(c.metrics)
            body.extend(c.body)
        return metrics, body

    def compile_glyph(self, g: GlyphDef, master_name, mode="static"):
        """-> dict(strokes=[Stroke], cuts=[[pts]], lsb, rsb, W, advance)."""
        ns, pens = self.master_ns(master_name)
        metrics, body = self.resolve(g)
        W = ev(metrics.get("w", "0"), ns)
        ns["W"] = W
        lsb = ev(metrics.get("lsb", "50"), ns)
        rsb = ev(metrics.get("rsb", "50"), ns)
        out = dict(strokes=[], cuts=[])
        self._run(body, ns, pens, out, g.name, depth=0, mode=mode)
        return dict(**out, lsb=lsb, rsb=rsb, W=W, advance=lsb + W + rsb)

    def _run(self, body, ns, pens, out, where, depth, mode="static"):
        if depth > 8:
            raise ValueError(f"{where}: parts nested too deeply")
        for kind, data, lineno, only in body:
            if only is not None and only != mode:
                continue
            try:
                if kind == "let":
                    for t in data:
                        k, v = t.split("=", 1)
                        ns[k] = ev(v, ns)
                elif kind == "cut":
                    if mode == "vf":
                        continue
                    out["cuts"].append([self._point(t, ns)[:2] for t in data])
                elif kind == "use":
                    part = self.parts.get(data[0])
                    if part is None:
                        raise ValueError(f"unknown part '{data[0]}'")
                    args = kv(data[1:])
                    missing = [p for p in part.params if p not in args]
                    if missing:
                        raise ValueError(f"part '{part.name}' needs {', '.join(missing)}")
                    pns = dict(ns)
                    palias = dict(ns.get("__palias", {}))
                    for k, v in args.items():
                        target = palias.get(v, v)
                        if target in pens:          # a pen passed as a parameter
                            palias[k] = target
                            pns[k] = ns[target]
                        else:
                            pns[k] = ev(v, ns)
                    pns["__palias"] = palias
                    self._run(part.body, pns, pens, out, f"{where} > {part.name}", depth + 1, mode)
                else:
                    out["strokes"].append(self._stroke(kind, data, ns, pens))
            except Exception as exc:
                raise ValueError(f"{where}, line {lineno}: {exc}") from None

    def _stroke(self, kind, data, ns, pens):
        pname, rest = data[0], data[1:]
        pname = ns.get("__palias", {}).get(pname, pname)
        if pname not in pens:
            raise ValueError(f"unknown pen '{pname}'")
        pv = dict(pens[pname])
        opts, pts_tok = {}, []
        for t in rest:
            if OPT.match(t):
                k, v = t.split("=", 1)
                opts[k] = v
            else:
                pts_tok.append(t)
        sns = {**ns, **pv}
        for k in ("wx", "wy", "rx", "ry", "ri", "k", "rt"):
            if k in opts:
                pv[k] = ev(opts[k], sns)
                sns[k] = pv[k]
        pen = PenSpec(pv["wx"], pv["wy"], pv.get("rx", 0), pv.get("ry", 0),
                      pv.get("ri", 0), pv.get("k", 0.552), pv.get("rt", 0))
        pts = []
        for t in pts_tok:
            x, y, mods = self._point(t, sns)
            pts.append(Pt(x, y, **mods))
        # radii relative to the stroke's own width (round-ended bowls of any size):
        # rxw/ryw x (skeleton width + pen width) for the outer corners, riw x (skeleton
        # width - pen width) for the inner ones; 0.5 gives semicircular ends
        if pts and any(pv.get(k, 0) for k in ("rxw", "ryw", "riw")):
            bw = max(p.x for p in pts) - min(p.x for p in pts)
            if pv.get("rxw", 0):
                pen.rx = pv["rxw"] * (bw + pen.wx)
            if pv.get("ryw", 0):
                pen.ry = pv["ryw"] * (bw + pen.wx)
            if pv.get("riw", 0):
                pen.ri = max(0.0, pv["riw"] * (bw - pen.wx))
        if len(pts) < 2:
            raise ValueError("a stroke needs at least two points")
        if kind == "fill" and len(pts) < 3:
            raise ValueError("a fill needs at least three points")
        return Stroke(pen, pts, closed=(kind == "closed"), fill=(kind == "fill"),
                      cap0=opts.get("cap0", "b"), cap1=opts.get("cap1", "b"))

    @staticmethod
    def _point(tok, ns):
        parts = tok.split(":")
        xy = split_top(parts[0], ",")
        if len(xy) != 2:
            raise ValueError(f"bad point '{tok}'")
        x, y = ev(xy[0], ns), ev(xy[1], ns)
        mods = {}
        for m in parts[1:]:
            if m == "s":
                mods["sharp"] = True
            elif m == "c":
                mods["curve"] = True
            elif m.startswith("rx="):
                mods["rxa"] = ev(m[3:], ns)
            elif m.startswith("ry="):
                mods["rya"] = ev(m[3:], ns)
            elif m.startswith("ri="):
                mods["ria"] = ev(m[3:], ns)
            elif m.startswith("rx"):
                mods["rxs"] = float(m[2:])
            elif m.startswith("ry"):
                mods["rys"] = float(m[2:])
            elif m.startswith("r"):
                mods["rxs"] = mods["rys"] = float(m[1:])
            elif m.startswith("t="):
                mods["t"] = ev(m[2:], ns)
            elif m.startswith("t"):
                mods["t"] = float(m[1:])
            else:
                raise ValueError(f"unknown point modifier ':{m}'")
        return x, y, mods
