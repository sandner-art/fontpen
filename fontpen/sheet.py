"""Drawing sheets: page layout, corner markers, page code, rectification.

A sheet is an A4 (or Letter) page at 300 dpi with
  * four ring markers in the corners (the top-left one has a dot, so a photo
    taken upside down is still read the right way round),
  * a 12-bit page code next to the top-left marker,
  * a grid of cells; each cell has a label strip and a drawing box whose
    guide lines (baseline, x-height, cap height, ascender, descender) are
    printed in light "drop-out" blue that the importer ignores.

Inside a drawing box, positions map linearly to font units (ux, uy ranges), so
whatever is drawn on the baseline lands on y = 0 and on the cap line on y = cap.
The exporter writes the layout as JSON next to the pages; the importer needs it.
"""
import json
import math
from dataclasses import asdict, dataclass, field

import numpy as np
from scipy import ndimage

PAGES = {"a4": (2480, 3508), "letter": (2550, 3300)}
GUIDE = (110, 160, 250)
GUIDE_LIGHT = (170, 200, 250)
BORDER = (185, 185, 185)


@dataclass
class Layout:
    page: tuple = PAGES["a4"]
    dpi: int = 300
    cols: int = 6
    margin: int = 100
    marker: int = 100
    label_h: int = 46
    pad: int = 8
    ux: tuple = (0.0, 1000.0)
    uy: tuple = (-260.0, 900.0)
    metrics: dict = field(default_factory=lambda: dict(cap=635, xh=490, asc=675, desc=-190))
    pages: list = field(default_factory=list)      # [[codepoint, ...], ...]
    title: str = ""
    mode: str = "blank"                            # blank | ghost | proof
    source: str = ""

    # ------------------------------------------------------------ geometry
    @property
    def size(self):
        return tuple(self.page)

    def grid(self):
        W, H = self.size
        left, right = self.margin, W - self.margin
        top = self.margin + self.marker + 60
        bottom = H - self.margin - self.marker - 20
        cw = (right - left) / self.cols
        s = (cw - 2 * self.pad) / (self.ux[1] - self.ux[0])
        ch = self.label_h + 2 * self.pad + s * (self.uy[1] - self.uy[0])
        rows = int((bottom - top) // ch)
        return dict(left=left, top=top, cw=cw, ch=ch, s=s, rows=rows)

    def per_page(self):
        return self.cols * self.grid()["rows"]

    def cell(self, i):
        """-> (cell rect, drawing-box rect) in page pixels for cell index i."""
        g = self.grid()
        r, c = divmod(i, self.cols)
        x0 = g["left"] + c * g["cw"]
        y0 = g["top"] + r * g["ch"]
        box = (x0 + self.pad, y0 + self.label_h + self.pad,
               x0 + g["cw"] - self.pad, y0 + g["ch"] - self.pad)
        return (x0, y0, x0 + g["cw"], y0 + g["ch"]), box

    def u2p(self, box, x, y):
        s = self.grid()["s"]
        return box[0] + (x - self.ux[0]) * s, box[1] + (self.uy[1] - y) * s

    def marker_centers(self):
        W, H = self.size
        m, k = self.margin, self.marker / 2
        return np.array([(m + k, m + k), (W - m - k, m + k), (W - m - k, H - m - k), (m + k, H - m - k)], float)

    def code_cells(self):
        x = self.margin + self.marker + 40
        y = self.margin + self.marker / 2
        return [(x + 40 * i + 14, y) for i in range(12)]

    # ------------------------------------------------------------ io
    def to_json(self, path):
        d = asdict(self)
        json.dump(d, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    @classmethod
    def from_json(cls, path):
        d = json.load(open(path, encoding="utf-8"))
        d["page"], d["ux"], d["uy"] = tuple(d["page"]), tuple(d["ux"]), tuple(d["uy"])
        return cls(**d)


# ---------------------------------------------------------------- page code
def code_bits(page_index):
    check = (page_index * 7 + 3) % 16
    v = (page_index << 4) | check
    return [(v >> (11 - i)) & 1 for i in range(12)]


def decode_bits(bits):
    v = 0
    for b in bits:
        v = (v << 1) | int(b)
    idx, check = v >> 4, v & 15
    return idx if (idx * 7 + 3) % 16 == check else None


# ---------------------------------------------------------------- drawing helpers
def draw_marker(draw, cx, cy, size, dot=False):
    h = size / 2
    draw.rectangle([cx - h, cy - h, cx + h, cy + h], fill=(0, 0, 0))
    q = size / 4
    draw.rectangle([cx - q, cy - q, cx + q, cy + q], fill=(255, 255, 255))
    if dot:
        d = size / 9
        draw.rectangle([cx - d, cy - d, cx + d, cy + d], fill=(0, 0, 0))


# ---------------------------------------------------------------- reading photos/scans
def to_gray(img):
    a = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
    return a[..., 0] * 0.299 + a[..., 1] * 0.587 + a[..., 2] * 0.114


def normalize(gray, size):
    """Divide by the local paper brightness so shadows and uneven light go away."""
    bg = ndimage.maximum_filter(gray, size=size)
    bg = ndimage.uniform_filter(bg, size=size)
    return np.clip(gray / np.maximum(bg, 0.05), 0, 1)


def find_markers(gray):
    """Locate the four ring markers. Returns 4x2 (x, y) array ordered TL, TR,
    BR, BL (page orientation, using the dotted marker), or None."""
    H, W = gray.shape
    f = max(1, int(round(max(H, W) / 1400)))
    small = gray[::f, ::f]
    norm = normalize(small, max(15, int(min(small.shape) / 25)))
    dark = norm < 0.55
    lab, n = ndimage.label(dark, structure=np.ones((3, 3)))
    side = min(small.shape)
    cands = []
    for i, sl in enumerate(ndimage.find_objects(lab), start=1):
        if sl is None:
            continue
        h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if not (0.012 * side <= max(h, w) <= 0.09 * side) or not (0.6 < h / w < 1.65):
            continue
        comp = lab[sl] == i
        filled = ndimage.binary_fill_holes(comp)
        area, farea = comp.sum(), filled.sum()
        if farea < 0.75 * h * w or (farea - area) < 0.12 * farea or (farea - area) > 0.5 * farea:
            continue
        cy, cx = ndimage.center_of_mass(filled)
        cy, cx = cy + sl[0].start, cx + sl[1].start
        # dot test: dark pixels at the very centre of the hole
        r0, c0 = int(round(cy)), int(round(cx))
        k = max(1, int(min(h, w) * 0.08))
        centre = dark[max(0, r0 - k):r0 + k + 1, max(0, c0 - k):c0 + k + 1]
        cands.append(dict(x=cx * f, y=cy * f, dot=centre.mean() > 0.5, size=max(h, w) * f))
    if len(cands) < 4:
        return None
    corners = [(0, 0), (W, 0), (W, H), (0, H)]
    chosen = []
    for cx, cy in corners:
        best = min((c for c in cands if c not in chosen), key=lambda c: math.hypot(c["x"] - cx, c["y"] - cy))
        chosen.append(best)
    pts = np.array([(c["x"], c["y"]) for c in chosen])
    centre = pts.mean(axis=0)
    ang = np.arctan2(pts[:, 1] - centre[1], pts[:, 0] - centre[0])
    order = list(np.argsort(ang))             # clockwise on screen (y points down)
    dots = [k for k, i in enumerate(order) if chosen[i]["dot"]]
    start = dots[0] if len(dots) == 1 else order.index(0)
    order = order[start:] + order[:start]
    return pts[order]


def rectify(img, layout, use_markers=True):
    """Photo or scan -> page-sized grayscale array (1 = paper) in layout pixels."""
    from skimage.transform import ProjectiveTransform, warp
    gray = to_gray(img)
    W, H = layout.size
    if use_markers:
        found = find_markers(gray)
        if found is None:
            raise ValueError("corner markers not found (use --no-markers for an exact page image)")
        t = ProjectiveTransform()
        t.estimate(layout.marker_centers(), found)
        page = warp(gray, t, output_shape=(H, W), order=1, cval=1.0)
    else:
        from skimage.transform import resize
        page = resize(gray, (H, W), order=1, anti_aliasing=True)
    return normalize(page, 61)


def read_code(page, layout):
    bits = []
    for x, y in layout.code_cells():
        x, y = int(x), int(y)
        bits.append(page[y - 8:y + 9, x - 8:x + 9].mean() < 0.5)
    return decode_bits(bits)
