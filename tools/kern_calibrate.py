"""Calibrate the auto-kerner's depth/alpha against a reference font's own
kerning (extracted with HarfBuzz into a JSON of pair -> value per weight).

usage: kern_calibrate.py DESIGN.fpn reference_kern.json
"""
import itertools
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np

from fontpen.dsl import Design
from fontpen.kerning import Kerner, profiles

design = Design.load(sys.argv[1])
ref = json.load(open(sys.argv[2]))
masters = {"200": "ExtraLight", "400": "Regular", "800": "ExtraBold"}
letters = "ABCDEFHIKLMOPTUXabcdehilmnopquxy"
by_char = {chr(g.unicode): g.name for g in design.glyphs if g.unicode}
names = [by_char[c] for c in letters]

prof = {}
info = {}
for w, m in masters.items():
    ns, _ = design.master_ns(m)
    prof[w] = profiles(design, m, set(names))
    info[w] = (ns["cap"], ns["xh"], ns["sv"])

pairs = list(itertools.product(letters, letters))
results = []
import itertools as it
for depth, beta, gamma in it.product((80, 120, 160), (0.4, 0.6, 0.8, 1.0), (0.2, 0.35, 0.5)):
    kern_by_w = {w: Kerner(prof[w], info[w][0], info[w][1], depth=depth, alpha=1.0, beta=beta,
                           gamma=gamma, sv=info[w][2], threshold=0) for w in masters}
    raw = {w: {(a, b): kern_by_w[w].raw_value(by_char[a], by_char[b]) for a, b in pairs} for w in masters}
    for alpha in (0.4, 0.6, 0.8, 1.0):
        errs, pred_all, ref_all = [], [], []
        for w in masters:
            for a, b in pairs:
                v = alpha * raw[w][(a, b)]
                v = int(round(v / 2.0) * 2)
                p = v if abs(v) >= 10 else 0
                r = ref[w].get(a + b, 0)
                pred_all.append(p); ref_all.append(r)
                if p or r:
                    errs.append(abs(p - r))
        pred_all, ref_all = np.array(pred_all), np.array(ref_all)
        corr = np.corrcoef(pred_all, ref_all)[0, 1] if pred_all.std() else 0
        results.append((np.mean(errs), corr, depth, alpha, int((pred_all != 0).sum() / 3), beta, gamma))
results.sort()
print("MAE  corr  depth alpha  pairs/weight beta gamma")
for r in results[:8]:
    print(f"{r[0]:5.1f} {r[1]:.2f}  {r[2]:4d}  {r[3]:.1f}   {r[4]:4d}   {r[5]}  {r[6]}")
best = max(results, key=lambda r: r[1])
print("best correlation:", f"{best[1]:.2f} MAE {best[0]:.1f} depth {best[2]} alpha {best[3]} beta {best[5]} gamma {best[6]} pairs {best[4]}")
depth, alpha, beta, gamma = best[2], best[3], best[5], best[6]
cap, xh, sv = info["400"]
k = Kerner(prof["400"], cap, xh, depth=depth, alpha=alpha, beta=beta, gamma=gamma, sv=sv, threshold=10)
print("\nRegular, best params — pair: auto / reference")
show = ["LT", "TA", "AT", "Tc", "Ta", "Te", "To", "Tn", "FA", "PA", "AU", "LU", "TO", "OT", "XO", "KO", "BX", "Ty", "AX", "HH", "nn", "oo", "cT", "co", "EA"]
print("  ".join(f"{p}:{k.pair(by_char[p[0]], by_char[p[1]])}/{ref['400'].get(p, 0)}" for p in show))
