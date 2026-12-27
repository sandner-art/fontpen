"""Extend the legacy `kern` table of a game font (made by game_kern.py) with the
designer's kerning for one more language, read with HarfBuzz from the font's
own GPOS, plus the same accent-zone collision fixes game_kern.py applies.

    python tools/kern_add_lang.py IN.ttf OUT.ttf --lang vi

Only pairs that involve at least one letter of the new language are added;
existing pairs stay as they are. Corrections go to GPOS as one extra pair
lookup, so GPOS-reading engines and the kern table agree.
"""
import argparse
import os
import sys

import numpy as np
from fontTools.ttLib import TTFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from game_kern import LANG, EXTRA, ROW, Y0, profiles, pair_kerning, add_gpos_lookup, kern_table  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("inp")
    ap.add_argument("out")
    ap.add_argument("--lang", default="vi")
    ap.add_argument("--partners", default="en")
    a = ap.parse_args()
    data = open(a.inp, "rb").read()
    font = TTFont(a.inp)
    cmap, hmtx = font.getBestCmap(), font["hmtx"]
    new = [c for c in LANG[a.lang] if ord(c) in cmap]
    partners = [c for c in "".join(LANG[l] for l in a.partners.split(",")) + EXTRA + "".join(new) if ord(c) in cmap]
    partners = sorted(set(partners) - set("  "))
    old = {}
    for st in font["kern"].kernTables:
        for p, v in st.kernTable.items():
            old[p] = old.get(p, 0) + v
    kern = pair_kerning(data, partners, cmap, hmtx)
    newg = {cmap[ord(c)] for c in new}
    kern = {p: v for p, v in kern.items() if (p[0] in newg or p[1] in newg) and p not in old}

    prof = profiles(font, sorted({cmap[ord(c)] for c in partners}))
    gx = cmap[ord("x")]
    xh = Y0 + ROW * (np.where(np.isfinite(prof[gx][0]))[0].max() + 1)
    gl = prof[cmap[ord("l")]]
    mid = (300 - Y0) // ROW
    stem = (hmtx[cmap[ord("l")]][0] - gl[1][mid]) - gl[0][mid]
    clear = max(12.0, 0.2 * stem)
    accent = np.zeros(len(gl[0]), bool)
    accent[int((xh + 20 - Y0) // ROW):] = True
    accent[:int((-20 - Y0) // ROW)] = True
    deltas, examples = {}, []
    for ca in partners:
        for cb in partners:
            ga, gb = cmap[ord(ca)], cmap[ord(cb)]
            if ga not in newg and gb not in newg:
                continue
            k = kern.get((ga, gb), old.get((ga, gb), 0))
            zone = (prof[ga][1] + prof[gb][0] + k)[accent]
            if not np.isfinite(zone).any():
                continue
            m = float(np.min(zone))
            if m < clear:
                fix = int(np.ceil((clear - m) / 2.0) * 2)
                deltas[(ga, gb)] = fix
                examples.append((ca + cb, k, k + fix))
    add_gpos_lookup(font, deltas)
    final = dict(old)
    for p, v in kern.items():
        final[p] = v
    for p, v in deltas.items():
        final[p] = final.get(p, 0) + v
    final = {p: v for p, v in final.items() if v}
    font["kern"] = kern_table(final)
    font.save(a.out)
    print(f"{os.path.basename(a.out)}: +{len(kern)} designer pairs for '{a.lang}', {len(deltas)} collision fixes, "
          f"kern table {len(old)} -> {len(final)}; e.g. "
          + " ".join(f"{p}:{k}->{n}" for p, k, n in sorted(examples, key=lambda e: e[1] - e[2])[:8]))


if __name__ == "__main__":
    main()
