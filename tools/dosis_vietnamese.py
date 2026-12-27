"""Dosis Game: Vietnamese letters are all in Dosis already; this adds what the
game build was missing:
  * spacing that works without kerning (legacy UI Text): where a Vietnamese
    letter's tilde, horn or stacked mark would touch a letter that can stand
    next to it in a Vietnamese word, its advance is widened on that side by
    just enough (legacy_space.py); every other glyph keeps its spacing
  * the designer's Vietnamese kerning in the legacy kern table (with collision
    fixes), for TextMeshPro
  * the dong sign ₫ made from Dosis's own đ and hyphen
  * hmtx of composites flagged USE_MY_METRICS made equal to what FreeType uses
    (the static cut from the variable font had kept ExtraLight advances for the
    44 dot-below letters; Unity was already right, HarfBuzz/browsers were not)

    python tools/dosis_vietnamese.py IN.ttf OUT.ttf
"""
import os
import subprocess
import sys
import tempfile

from fontTools.ttLib import TTFont

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from add_vietnamese import add_dong, VIET  # noqa: E402
from game_kern import LANG  # noqa: E402
from legacy_space import widen_for_pairs, sync_use_my_metrics  # noqa: E402
import unicodedata  # noqa: E402


def narrow_tilde(f, scale=0.72):
    """ĩ and Ĩ: Dosis's tilde is far wider than the i; give them a narrower one
    (scaled, strokes thickened back with embolden_xy) centred where the old one was."""
    import vn_shapes as S
    glyf, hmtx = f["glyf"], f["hmtx"]
    cmap = f.getBestCmap()
    src = None
    for ch in "ĩĨ":
        g = glyf[cmap[ord(ch)]]
        if g.isComposite():
            src = next((c.glyphName for c in g.components[1:] if "tilde" in c.glyphName), src)
    if src is None:
        return
    sh = S.from_glyph(f, src)
    b = S.bounds(sh)
    # stroke thickness: horizontal run through the middle of the left end
    T = 0.0
    r = S.raster(sh, b[0], b[1], b[2] - b[0] + 1, b[3] - b[1] + 1)
    import numpy as np
    for row in r:
        xs = np.where(row)[0]
        if len(xs):
            T = max(T, float(xs[np.argmax(np.diff(np.r_[xs, 1e9]) > 1)] - xs[0] + 1) if len(xs) else 0)
            break
    T = max(T, 0.1 * (b[2] - b[0]))
    cx = (b[0] + b[2]) / 2
    nar = S.embolden_xy(S.scale(sh, scale, 1.0, cx, 0), (1 - scale) * T, 0)
    nb = S.bounds(nar)
    nar = S.move(nar, cx - (nb[0] + nb[2]) / 2, 0)
    name = src + ".narrow"
    gl = S.to_glyph(S.orient(nar))
    gl.recalcBounds(glyf)
    order = list(f.getGlyphOrder()) + [name]
    glyf.glyphs[name] = gl
    glyf.glyphOrder = order
    f.setGlyphOrder(order)
    hmtx[name] = (hmtx[src][0], gl.xMin)
    if "GDEF" in f and f["GDEF"].table.GlyphClassDef:
        f["GDEF"].table.GlyphClassDef.classDefs[name] = 3 if hmtx[src][0] == 0 else 1
    for ch in "ĩĨ":
        for c in glyf[cmap[ord(ch)]].components:
            if c.glyphName == src:
                c.glyphName = name


def main():
    inp, out = sys.argv[1], sys.argv[2]
    others = set("".join(v for k, v in LANG.items() if k != "vi"))
    f = TTFont(inp)
    synced = sync_use_my_metrics(f)
    if synced:
        print(os.path.basename(out), f"hmtx synced with USE_MY_METRICS for {len(synced)} composites")
    cmap = f.getBestCmap()
    narrow_tilde(f)
    viet = {cmap[ord(ch)] for ch in VIET if ord(ch) in cmap}
    stem = f["hmtx"][cmap[ord("l")]][0]
    changes = widen_for_pairs(f, viet, margin=0.5 * max(12.0, 0.06 * stem))
    print(os.path.basename(out), "widened:", " ".join(f"{chr(c)}{changes[g]}" for c, g in sorted(cmap.items()) if g in changes),
          "| of these also used outside Vietnamese:", " ".join(chr(c) for c, g in sorted(cmap.items())
                                                              if g in changes and chr(c) in others) or "none")
    with tempfile.TemporaryDirectory() as td:
        w = os.path.join(td, "w.ttf")
        f.save(w)
        tmp = os.path.join(td, "k.ttf")
        subprocess.run([sys.executable, os.path.join(HERE, "kern_add_lang.py"), w, tmp, "--lang", "vi"], check=True)
        f = TTFont(tmp)
        add_dong(f)
        os2 = f["OS/2"]
        os2.recalcUnicodeRanges(f)
        os2.ulCodePageRange1 |= 1 << 8
        f.save(out)


if __name__ == "__main__":
    main()
