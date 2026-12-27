"""Spacing that works without kerning (Unity's legacy UI Text ignores kerning).

widen_for_pairs(): for each accented letter, look at the letters that can
actually stand next to it in a Vietnamese word (vietnamese_pairs()) and measure
the ink gap with NO kerning, row by row over the full height. Only where a mark
(tilde, horn, a tone mark beside the circumflex) would come closer than
`margin` to such a neighbour is the advance widened on that side, by just
enough. Everything else keeps the designer's spacing exactly. Composite glyphs
lose USE_MY_METRICS, which would otherwise make FreeType (Unity) ignore the
new advance.
"""
import unicodedata

import numpy as np

from game_kern import profiles

BASES = "aăâeêioôơuưy"
TONES = ["", "\u0300", "\u0301", "\u0309", "\u0303", "\u0323"]
CONS = "bcdđghklmnpqrstvx"
FINALS = "cmngpt" + "iyou"
CLUSTERS = "ai ao au ay âu ây eo êu ia iê iu oa oă oe oi ôi ơi ua uâ uê ui uô uơ uy ưa ưi ươ ưu yê ya".split()


def vietnamese_pairs():
    """Letter pairs that occur inside Vietnamese words (one tone mark per
    syllable; words are separated by spaces), lower case, upper case and
    capitalised."""
    nfc = lambda b, t: unicodedata.normalize("NFC", b + t)  # noqa: E731
    vowels = sorted({nfc(b, t) for b in BASES for t in TONES})
    out = set()
    for v in vowels:
        for c in CONS:
            out.add(c + v)
        for f in FINALS:
            out.add(v + f)
    for cl in CLUSTERS:
        for t in TONES:
            out.add(nfc(cl[0], t) + cl[1])
            out.add(cl[0] + nfc(cl[1], t))
    for c in CONS:                      # ch gh kh nh ph th, gi, tr
        for d in "hgr":
            out.add(c + d)
    caps = {p.upper() for p in out}
    init = {p[0].upper() + p[1:] for p in out}
    return sorted(out | caps | init)


def _base(ch):
    return {"đ": "d", "Đ": "D"}.get(ch, unicodedata.normalize("NFD", ch)[0])


def widen_for_pairs(font, glyphs, margin, pairs=None):
    """Widen `glyphs` (names) where, in a real pair, a mark brings the neighbour
    closer than `margin` -- and closer than the same pair without marks is
    (so a tight designer pair like K+A stays exactly as tight in KẠ)."""
    cmap, hmtx, glyf = font.getBestCmap(), font["hmtx"], font["glyf"]
    pairs = pairs or vietnamese_pairs()
    pairs = [p for p in pairs if all(ord(c) in cmap and ord(_base(c)) in cmap for c in p)]
    names = sorted({cmap[ord(c)] for p in pairs for c in p} | {cmap[ord(_base(c))] for p in pairs for c in p})
    prof = profiles(font, names)
    glyphs = set(glyphs)

    def gap(a, b):
        d = prof[a][1] + prof[b][0]
        d = d[np.isfinite(d)]
        return float(d.min()) if len(d) else 1e9
    need = {}
    for pa, pb in pairs:
        a, b = cmap[ord(pa)], cmap[ord(pb)]
        if a not in glyphs and b not in glyphs:
            continue
        target = min(margin, gap(cmap[ord(_base(pa))], cmap[ord(_base(pb))]))
        short = target - gap(a, b)
        if short <= 0:
            continue
        # the accented glyph whose ink reaches out more takes the extra space
        if b in glyphs and (a not in glyphs or _marks_extent(prof, b, 0) <= _marks_extent(prof, a, 1)):
            l, r = need.get(b, (0, 0))
            need[b] = (max(l, short), r)
        else:
            l, r = need.get(a, (0, 0))
            need[a] = (l, max(r, short))
    changes = {}
    for g, (dl, dr) in need.items():
        dl, dr = int(np.ceil(dl)), int(np.ceil(dr))
        gl = glyf[g]
        if gl.isComposite():
            for c in gl.components:
                c.x += dl
                c.flags &= ~0x0200
        elif gl.numberOfContours > 0:
            gl.coordinates.translate((dl, 0))
        gl.recalcBounds(glyf)
        adv, lsb = hmtx[g]
        hmtx[g] = (adv + dl + dr, gl.xMin if gl.numberOfContours else lsb + dl)
        changes[g] = (dl, dr)
    return changes


def _marks_extent(prof, g, side):
    v = prof[g][side]
    v = v[np.isfinite(v)]
    return float(v.min()) if len(v) else 1e9


def widen(font, glyph_base, margin):
    """glyph_base: {glyph: base glyph}. Returns {glyph: (left_added, right_added)}."""
    hmtx, glyf = font["hmtx"], font["glyf"]
    names = sorted(set(glyph_base) | set(glyph_base.values()))
    prof = profiles(font, names)
    changes = {}
    for g, base in glyph_base.items():
        lg, rg = prof[g]
        lb, rb = prof[base]
        if not np.isfinite(lg).any() or not np.isfinite(lb).any():
            continue
        need_l = min(margin, float(np.min(lb[np.isfinite(lb)])))
        need_r = min(margin, float(np.min(rb[np.isfinite(rb)])))
        dl = int(np.ceil(max(0.0, need_l - float(np.min(lg[np.isfinite(lg)])))))
        dr = int(np.ceil(max(0.0, need_r - float(np.min(rg[np.isfinite(rg)])))))
        if not dl and not dr:
            continue
        gl = glyf[g]
        if gl.isComposite():
            for c in gl.components:
                c.x += dl
                c.flags &= ~0x0200
        elif gl.numberOfContours > 0:
            gl.coordinates.translate((dl, 0))
        gl.recalcBounds(glyf)
        adv, lsb = hmtx[g]
        hmtx[g] = (adv + dl + dr, gl.xMin if gl.numberOfContours else lsb + dl)
        changes[g] = (dl, dr)
    return changes


def sync_use_my_metrics(font):
    """Composite glyphs flagged USE_MY_METRICS are drawn by FreeType (Unity) with
    the advance of the flagged component, whatever hmtx says. Static instances
    cut from a variable font can keep a stale hmtx advance for such glyphs
    (HarfBuzz, browsers and our own checks then see a different width than
    Unity). Make hmtx agree with what FreeType does. Returns the glyphs fixed."""
    glyf, hmtx = font["glyf"], font["hmtx"]
    fixed = []
    for name in font.getGlyphOrder():
        g = glyf[name]
        if not g.isComposite():
            continue
        for c in g.components:
            if c.flags & 0x0200:
                adv = hmtx[c.glyphName][0]
                if hmtx[name][0] != adv:
                    g.recalcBounds(glyf)
                    hmtx[name] = (adv, g.xMin)
                    fixed.append(name)
                break
    return fixed
