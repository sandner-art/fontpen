"""Checks for the Vietnamese build: coverage, OTS, vertical extent and
collisions of real Vietnamese letter pairs with NO kerning (what Unity's
legacy UI Text shows).   python tools/vn_check.py font.ttf [...]"""
import os
import sys
import unicodedata

import numpy as np
from fontTools.ttLib import TTFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from game_kern import profiles, ROW, Y0  # noqa: E402
from add_vietnamese import VIET, COMBINING  # noqa: E402

from legacy_space import vietnamese_pairs as pairs  # noqa: E402


def main():
    PAIRS = pairs()
    for path in sys.argv[1:]:
        f = TTFont(path)
        cmap, hmtx = f.getBestCmap(), f["hmtx"]
        miss = [c for c in VIET + "₫" if ord(c) not in cmap] + [hex(c) for c in COMBINING if c not in cmap]
        gs = sorted({cmap[ord(c)] for p in PAIRS for c in p if ord(c) in cmap} | {cmap[ord("l")]})
        prof = profiles(f, gs)
        gl = prof[cmap[ord("l")]]
        mid = int((300 - Y0) // ROW)
        stem = (hmtx[cmap[ord("l")]][0] - gl[1][mid]) - gl[0][mid]
        clear = max(12.0, 0.2 * stem)
        bad, close = [], []
        for p in PAIRS:
            if any(ord(c) not in cmap for c in p):
                continue
            a, b = cmap[ord(p[0])], cmap[ord(p[1])]
            d = prof[a][1] + prof[b][0]
            d = d[np.isfinite(d)]
            if not len(d):
                continue
            g = float(d.min())
            if g < 0:
                bad.append((g, p))
            elif g < clear:
                close.append((g, p))
        from fontTools.pens.boundsPen import BoundsPen
        gset = f.getGlyphSet()
        top = bot = 0
        for c in VIET:
            if ord(c) in cmap:
                bp = BoundsPen(gset)
                gset[cmap[ord(c)]].draw(bp)
                top, bot = max(top, bp.bounds[3]), min(bot, bp.bounds[1])
        ots = "?"
        try:
            import ots as _ots
            r = _ots.sanitize(path, os.devnull, capture_output=True)
            ots = "OK" if r.returncode == 0 else "FAIL " + r.stderr.decode()[:200]
        except Exception as e:  # noqa: BLE001
            ots = f"n/a ({e})"
        print(f"{os.path.relpath(path)}: missing {miss or 'none'}; OTS {ots}; "
              f"Vietnamese top {top:.0f} / bottom {bot:.0f} (hhea {f['hhea'].ascent}/{f['hhea'].descent}); "
              f"{len(PAIRS)} letter pairs without kerning: {len(bad)} overlap, {len(close)} closer than {clear:.0f}"
              + (": " + " ".join(f"{p}({g:.0f})" for g, p in sorted(bad)[:12]) if bad else "")
              + (" | close: " + " ".join(f"{p}({g:.0f})" for g, p in sorted(close)[:12]) if close else ""))


if __name__ == "__main__":
    main()
