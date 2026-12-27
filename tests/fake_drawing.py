"""Make a convincing 'hand-drawn' sheet for testing sheet_import.py: letters of
any font are reduced to their centerlines, wobbled like a hand would, and
re-inked with a round marker of slightly varying pressure, onto an exported
blank template page. Optionally the page is turned into a phone photo
(perspective, table, uneven light, warm white balance, blur, noise, JPEG).

usage: fake_drawing.py LAYOUT.json PAGE.png OUT.png --font Some.ttf [--stroke 72]
                       [--seed 1] [--photo OUT.jpg] [--upside-down]
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np
from fontTools.misc.transform import Transform
from fontTools.pens.freetypePen import FreeTypePen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from PIL import Image, ImageFilter
from scipy import ndimage
from skimage.morphology import skeletonize

from fontpen.sheet import Layout


def photo(img, out, rng, upside_down=False):
    from skimage.transform import ProjectiveTransform, warp
    im = np.asarray(img.convert("RGB"), dtype=np.float32) / 255
    H, W = im.shape[:2]
    FW, FH = 3000, 4000
    page = np.array([(0, 0), (W, 0), (W, H), (0, H)], float)
    quad = np.array([(310, 420), (2690, 300), (2840, 3760), (180, 3610)], float)
    if upside_down:
        quad = quad[[2, 3, 0, 1]]
    t = ProjectiveTransform()
    t.estimate(quad, page)
    o = np.stack([warp(im[..., c], t, output_shape=(FH, FW), order=1, cval=-1) for c in range(3)], -1)
    bg = o[..., 0] < 0
    yy, xx = np.mgrid[0:FH, 0:FW]
    o[bg] = (0.42, 0.36, 0.30)
    o *= (0.72 + 0.33 * (xx / FW) * (1 - 0.4 * yy / FH))[..., None]
    o *= np.array([1.0, 0.97, 0.9])
    o += rng.normal(0, 0.025, o.shape)
    Image.fromarray((np.clip(o, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.6)).save(out, quality=80)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("layout")
    ap.add_argument("page")
    ap.add_argument("out")
    ap.add_argument("--font", required=True)
    ap.add_argument("--stroke", type=float, default=72, help="marker width in font units")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--photo")
    ap.add_argument("--upside-down", action="store_true")
    a = ap.parse_args()
    rng = np.random.default_rng(a.seed)
    L = Layout.from_json(a.layout)
    base = Image.open(a.page).convert("RGB")
    idx = int(a.page.rsplit("-p", 1)[1].split(".")[0]) - 1
    tt = TTFont(a.font)
    cmap, gs = tt.getBestCmap(), tt.getGlyphSet()
    capt = getattr(tt["OS/2"], "sCapHeight", 0)
    if not capt:
        from fontTools.pens.boundsPen import BoundsPen
        b = BoundsPen(gs)
        gs[cmap[ord("H")]].draw(b)
        capt = b.bounds[3]
    k = L.metrics["cap"] / capt
    s2 = 2 * L.grid()["s"]
    canvas = np.asarray(base, dtype=np.float32)
    for i, cp in enumerate(L.pages[idx]):
        if cp not in cmap:
            continue
        _, box = L.cell(i)
        bw, bh = int(box[2] - box[0]), int(box[3] - box[1])
        g = gs[cmap[cp]]
        rec = DecomposingRecordingPen(gs)
        g.draw(rec)
        adv = g.width * k
        dx = (L.ux[0] + L.ux[1] - adv) / 2
        ang = np.radians(rng.normal(0, 1.2))
        sc = 1 + rng.normal(0, 0.025)
        dy = rng.normal(0, 6)
        pen = FreeTypePen(None)
        c, s_ = np.cos(ang) * sc * k, np.sin(ang) * sc * k
        rec.replay(TransformPen(pen, (c, s_, -s_, c, dx, dy)))
        arr = pen.array(width=2 * bw, height=2 * bh, contain=False,
                        transform=Transform(s2, 0, 0, s2, -L.ux[0] * s2, -L.uy[0] * s2)) > 0.5
        sk = skeletonize(arr)
        # small separate shapes (dots of i, j, !, ?, periods) are a single marker tap
        lab, n = ndimage.label(arr)
        for j, sl in enumerate(ndimage.find_objects(lab), start=1):
            if max(sl[0].stop - sl[0].start, sl[1].stop - sl[1].start) < 1.6 * a.stroke * s2:
                sk[sl][lab[sl] == j] = False
                cy, cx = ndimage.center_of_mass(lab == j)
                sk[int(cy), int(cx)] = True
        rr, cc = np.nonzero(sk)
        if len(rr) == 0:
            continue
        fx = ndimage.gaussian_filter(rng.normal(size=arr.shape), 45)
        fy = ndimage.gaussian_filter(rng.normal(size=arr.shape), 45)
        fx *= 3.5 / (fx.std() + 1e-9)
        fy *= 3.5 / (fy.std() + 1e-9)
        r2 = np.clip(np.round(rr + fy[rr, cc]).astype(int), 0, arr.shape[0] - 1)
        c2 = np.clip(np.round(cc + fx[rr, cc]).astype(int), 0, arr.shape[1] - 1)
        pts = np.zeros_like(arr)
        pts[r2, c2] = True
        pts = ndimage.binary_dilation(pts, iterations=2)
        dist = ndimage.distance_transform_edt(~pts)
        nz = ndimage.gaussian_filter(rng.normal(size=arr.shape), 60)
        press = np.clip(1 + 0.06 * nz / (nz.std() + 1e-12), 0.85, 1.15)
        radius = a.stroke / 2 * s2 * press
        alpha = np.clip(radius - dist + 0.5, 0, 1)
        alpha = alpha.reshape(bh, 2, bw, 2).mean(axis=(1, 3)) * rng.uniform(0.88, 0.97)
        y0, x0 = int(box[1]), int(box[0])
        reg = canvas[y0:y0 + bh, x0:x0 + bw]
        ink = np.array([28, 28, 40], np.float32)
        canvas[y0:y0 + bh, x0:x0 + bw] = reg * (1 - alpha[..., None]) + ink * alpha[..., None]
    out = Image.fromarray(np.clip(canvas, 0, 255).astype(np.uint8))
    out.save(a.out)
    if a.photo:
        photo(out, a.photo, rng, a.upside_down)
    print("saved", a.out, a.photo or "")


if __name__ == "__main__":
    main()
