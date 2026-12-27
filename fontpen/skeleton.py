"""Centerline tracing: binary glyph image -> strokes in font units.

Used by tools/trace_skeleton.py (glyphs of a reference font) and
tools/sheet_import.py (scanned or generated drawing sheets).

Pipeline: skeletonize -> skeleton graph (skan) -> prune short spurs (repeat)
-> simplify paths (Ramer-Douglas-Peucker) -> merge branches through junctions
-> snap near-horizontal / near-vertical segments -> square chamfered corners
-> extend free ends. Closed loops become closed strokes, tiny components dots,
and junctions get a small joint fill.
"""
import math

import numpy as np
from scipy import ndimage
from skan import Skeleton, summarize
from skimage.morphology import skeletonize


class Raster:
    """Maps image pixels (row 0 at the top) to font units."""

    def __init__(self, px, x0, y0, height):
        self.px, self.x0, self.y0, self.h = px, x0, y0, height

    def to_units(self, rc):
        r, c = rc[:, 0], rc[:, 1]
        x = (c + 0.5) / self.px + self.x0
        y = (self.h - 1 - r + 0.5) / self.px + self.y0
        return np.stack([x, y], axis=1)


def rdp(pts, eps):
    if len(pts) < 3:
        return pts
    a, b = pts[0], pts[-1]
    ab = b - a
    n = np.hypot(*ab)
    if n < 1e-9:
        d = np.hypot(*(pts - a).T)
    else:
        d = np.abs(ab[0] * (pts[:, 1] - a[1]) - ab[1] * (pts[:, 0] - a[0])) / n
    i = int(np.argmax(d))
    if d[i] > eps:
        left = rdp(pts[: i + 1], eps)
        right = rdp(pts[i:], eps)
        return np.vstack([left[:-1], right])
    return np.vstack([a, b])


def graph_paths(skel, spur, raster):
    """Prune spurs (junction-to-endpoint branches shorter than `spur` units)
    until stable; return [(points, kind, degrees)] with kind 0 open, 3 cycle."""
    skel = skel.copy()
    for _ in range(4):
        if skel.sum() < 2:
            return []
        sk = Skeleton(skel)
        summ = summarize(sk, separator="_")
        removed = False
        for i, row in summ.iterrows():
            if row["branch_type"] == 1 and row["branch_distance"] / raster.px < spur:
                coords = sk.path_coordinates(i).astype(int)
                deg = sk.degrees[sk.path(i)]
                for (r, c), dg in zip(coords, deg):
                    if dg <= 2:              # keep the junction pixel itself
                        skel[r, c] = False
                removed = True
        if not removed:
            break
        skel = skeletonize(skel)
    if skel.sum() < 2:
        return []
    sk = Skeleton(skel)
    summ = summarize(sk, separator="_")
    out = []
    for i, row in summ.iterrows():
        pts = raster.to_units(sk.path_coordinates(i))
        out.append((pts, int(row["branch_type"]), sk.degrees[sk.path(i)]))
    return out


def snap(pts, deg_tol=12.0):
    pts = pts.copy()
    for _ in range(2):
        for i in range(len(pts) - 1):
            dx, dy = pts[i + 1] - pts[i]
            ang = math.degrees(math.atan2(abs(dy), abs(dx)))
            if ang < deg_tol:
                m = (pts[i, 1] + pts[i + 1, 1]) / 2
                pts[i, 1] = pts[i + 1, 1] = m
            elif ang > 90 - deg_tol:
                m = (pts[i, 0] + pts[i + 1, 0]) / 2
                pts[i, 0] = pts[i + 1, 0] = m
    return pts


def axis(seg, tol=12.0):
    dx, dy = seg[1] - seg[0]
    ang = math.degrees(math.atan2(abs(dy), abs(dx)))
    return "h" if ang < tol else ("v" if ang > 90 - tol else None)


def square_corners(pts, closed=False, max_run=220.0):
    """Replace runs of diagonal 'chamfer' segments that sit between a horizontal
    and a vertical segment by a single corner point (the pen rounds it)."""
    pts = [np.array(p, float) for p in pts]
    for _ in range(200):
        n = len(pts)
        if n < 4:
            break
        nseg = n if closed else n - 1
        kinds = [axis((pts[k], pts[(k + 1) % n])) for k in range(nseg)]
        done = True
        for i in range(nseg):
            if kinds[i] is None:
                continue
            j, run = i + 1, 0.0
            while j < i + nseg and (closed or j < nseg) and kinds[j % nseg] is None:
                run += np.hypot(*(pts[(j + 1) % n] - pts[j % n]))
                j += 1
            if j == i + 1 or run > max_run or (not closed and j >= nseg):
                continue
            kj, ki = kinds[j % nseg], kinds[i]
            if kj is None or kj == ki:
                continue
            if closed:                      # rotate so segment i starts at index 0
                pts = pts[i:] + pts[:i]
                j -= i
                i = 0
            a0, b0 = pts[i], pts[j % len(pts)]
            corner = np.array([b0[0], a0[1]]) if ki == "h" else np.array([a0[0], b0[1]])
            pts = pts[:i + 1] + [corner] + pts[j + 1:] if not closed or j + 1 <= len(pts) else pts
            done = False
            break
        if done:
            break
    out = [pts[0]]
    for q in pts[1:]:
        if np.hypot(*(q - out[-1])) > 1.0:
            out.append(q)
    return np.array(out)


def merge_paths(paths, tol=12.0, max_dev=40.0):
    """Cluster path ends into nodes; join the best-aligned branches through each
    node into one path. Returns (open_paths, closed_paths, junction_points)."""
    opens = [p.copy() for p, kind in paths if kind != 3]
    closed = [p for p, kind in paths if kind == 3]
    ends = []
    for pi, p in enumerate(opens):
        ends.append((pi, 0, p[0]))
        ends.append((pi, -1, p[-1]))
    nodes = []          # list of (center, [(pi, end)])
    for pi, e, pt in ends:
        for nd in nodes:
            if np.hypot(*(nd[0] - pt)) < tol:
                nd[1].append((pi, e))
                nd[0] = (nd[0] * (len(nd[1]) - 1) + pt) / len(nd[1])
                break
        else:
            nodes.append([pt.copy(), [(pi, e)]])
    for nd in nodes:
        for pi, e in nd[1]:
            opens[pi][e] = nd[0]
    # drop skeleton wiggles near junctions: interior points close to a junction end
    for nd in nodes:
        if len(nd[1]) < 2:
            continue
        for pi, e in nd[1]:
            p = opens[pi]
            if len(p) <= 2:
                continue
            if e == 0:
                k = 1
                while k < len(p) - 1 and np.hypot(*(p[k] - nd[0])) < 30:
                    k += 1
                opens[pi] = np.vstack([p[:1], p[k:]])
            else:
                k = len(p) - 2
                while k > 0 and np.hypot(*(p[k] - nd[0])) < 30:
                    k -= 1
                opens[pi] = np.vstack([p[:k + 1], p[-1:]])
    # drop tiny fragments that only connect junctions (skeleton noise)
    keep = []
    for i, p in enumerate(opens):
        L = float(np.sum(np.hypot(*np.diff(p, axis=0).T)))
        keep.append(L >= 12)
    alive = {i: opens[i] for i in range(len(opens)) if keep[i]}
    # node ids each path passes through; merging must not revisit a node
    node_of = {}
    for ni, nd in enumerate(nodes):
        for pi, e in nd[1]:
            node_of[(pi, e)] = ni
    visits = {i: {node_of[(i, 0)], node_of[(i, -1)]} for i in alive}

    def direction(p, at_start):
        q = p if at_start else p[::-1]
        L = 0.0
        for k in range(1, len(q)):
            L += np.hypot(*(q[k] - q[k - 1]))
            if L > 40 or k == len(q) - 1:
                v = q[k] - q[0]
                return v / (np.hypot(*v) + 1e-9)

    junctions = []
    for ni, (center, members) in enumerate(nodes):
        members = [(pi, e) for pi, e in members if pi in alive]
        if len(members) < 2:
            continue
        if len(members) >= 3:
            junctions.append(center)
        used = set()
        cands = []
        for a in range(len(members)):
            for b in range(a + 1, len(members)):
                (pa, ea), (pb, eb) = members[a], members[b]
                if pa == pb:
                    continue
                da = direction(alive[pa], ea == 0)
                db = direction(alive[pb], eb == 0)
                dev = math.degrees(math.acos(max(-1, min(1, float(-da @ db)))))
                cands.append((dev, a, b))
        cands.sort()
        for dev, a, b in cands:
            if dev > max_dev and len(members) >= 3:
                break
            if a in used or b in used:
                continue
            (pa, ea), (pb, eb) = members[a], members[b]
            if pa not in alive or pb not in alive or pa == pb:
                continue
            if (visits[pa] & visits[pb]) - {ni}:
                continue                     # would close a loop / cross itself
            A = alive[pa] if ea == -1 else alive[pa][::-1]
            B = alive[pb] if eb == 0 else alive[pb][::-1]
            alive[pa] = np.vstack([A, B[1:]])
            visits[pa] = visits[pa] | visits[pb]
            del alive[pb]
            # re-point node members: the merged path starts where A started (pa's
            # other end) and ends where B ends (pb's other end); the two ends
            # joined here are now interior
            for nd in nodes:
                upd = []
                for q, e in nd[1]:
                    if (q, e) in ((pa, ea), (pb, eb)) and nd is nodes[ni]:
                        upd.append((q, e))           # keep this node's own list intact
                    elif q == pa:
                        upd.append((pa, 0))
                    elif q == pb:
                        upd.append((pa, -1))
                    else:
                        upd.append((q, e))
                nd[1] = upd
            used.update((a, b))
    return list(alive.values()), closed, junctions


def _at(rev, d, t):
    """Point at arc length t along rev (cumulative lengths d)."""
    k = int(np.searchsorted(d, t))
    k = min(max(k, 1), len(rev) - 1)
    f = (t - d[k - 1]) / max(d[k] - d[k - 1], 1e-9)
    return rev[k - 1] + (rev[k] - rev[k - 1]) * f


def _fix_end(p, width, img, raster, back):
    """Rebuild the free end p[-1]: the last bit of a skeleton bends into a corner
    of the stroke end, so drop it, take the stroke's direction from further in,
    and walk along that direction to the edge of the ink."""
    rev = p[::-1]
    d = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(rev, axis=0).T))])
    L = d[-1]
    if L < 2.5 * width:
        v = p[-1] - p[-2]
        n = np.hypot(*v)
        if n < 1e-6:
            return p
        start, dirv, keep = p[-1], v / n, p[:-1]
    else:
        a = _at(rev, d, 1.2 * width)
        # direction of the straight segment the end sits on (not across a corner)
        k = int(np.argmax(d > 1.2 * width))
        b = rev[k]
        if np.hypot(*(b - a)) < 0.3 * width and k + 1 < len(rev):
            b = rev[k + 1]
        dirv = (a - b) / max(np.hypot(*(a - b)), 1e-9)
        keep = rev[d > 1.2 * width][::-1]
        if len(keep) and np.hypot(*(keep[-1] - a)) > 1.0:
            keep = np.vstack([keep, a])
        start = a
    tip = _march(img, raster, start, dirv, 3 * width)
    end = tip - dirv * back if np.hypot(*(tip - start)) > back else start
    return np.vstack([keep[:-1] if len(keep) and np.hypot(*(keep[-1] - start)) < 1.0 else keep, end]) \
        if len(keep) else np.vstack([p[:1], end])


def _march(img, raster, pt, d, limit):
    """Walk from pt along unit direction d while inside the ink; -> tip point."""
    h, w = img.shape
    step = 0.5 / raster.px
    q, tip, gone = np.array(pt, float), np.array(pt, float), 0.0
    while gone < limit:
        q = q + d * step
        gone += step
        c = int((q[0] - raster.x0) * raster.px)
        r = int(h - 1 - (q[1] - raster.y0) * raster.px)
        if not (0 <= r < h and 0 <= c < w) or not img[r, c]:
            break
        tip = q.copy()
    return tip


def trace(img, raster, eps=8.0, spur=30.0, extend=14.0, junction_tol=14.0, tip=None, width=None,
          square=True):
    """Binary image (True = ink) -> list of ('closed'|'stroke', [(x, y)...]),
    ('dot', (x, y)) and ('joint', (x, y)) items in font units.

    Free stroke ends: by default extended by `extend` units. With tip="butt" or
    tip="round" (needs the stroke `width`), the bent last bit of skeleton is cut
    off, and the end is found by walking along the stroke to the edge of the ink:
    butt ends sit on the edge, round ends half a width inside it.
    square=False keeps curves and chamfers as drawn instead of squaring them."""
    skel = skeletonize(img)
    paths = graph_paths(skel, spur, raster)
    simp = []
    for pts, kind, deg in paths:
        simp.append((pts, 3) if kind == 3 else (rdp(pts, eps), kind))
    opens, loops, junctions = merge_paths(simp)
    loop_pts = np.vstack(loops) if loops else None
    contacts = []
    body = []
    for pts in loops:
        if float(np.sum(np.hypot(*np.diff(pts, axis=0).T))) < 40:
            continue                          # tiny skeleton loop at a junction
        p = rdp(np.vstack([pts, pts[:1]]), eps)[:-1]
        p = square_corners(snap(p), closed=True) if (square and len(p) >= 4) else snap(p)
        if len(p) >= 3:
            body.append(("closed", [tuple(q) for q in p]))
    for p in opens:
        span = np.hypot(*(p[-1] - p[0])) if len(p) > 1 else 0
        if len(p) < 2 or (span < 22 and len(p) == 2):
            body.append(("dot", tuple(p.mean(axis=0))))
            continue
        free = [not any(np.hypot(*(p[e] - j)) < junction_tol for j in junctions) for e in (0, -1)]
        if tip and loop_pts is not None:
            # an end that touches a closed loop (the stem of an 'a' on its bowl) is a junction too
            for k, e in enumerate((0, -1)):
                if free[k] and np.min(np.hypot(*(loop_pts - p[e]).T)) < junction_tol:
                    free[k] = False
                    contacts.append(p[e].copy())
        p = snap(p)
        if square:
            p = square_corners(p, closed=False)
        if not tip:
            free = [not any(np.hypot(*(p[e] - j)) < junction_tol for j in junctions) for e in (0, -1)]
            for k, (end, nb) in enumerate(((0, 1), (-1, -2))):
                v = p[end] - p[nb]
                n = np.hypot(*v)
                if free[k] and n > 1e-6:
                    p[end] = p[end] + v / n * extend
        else:
            back = width / 2 if tip == "round" else 0.0
            if free[1]:
                p = _fix_end(p, width, img, raster, back)
            if free[0]:
                p = _fix_end(p[::-1], width, img, raster, back)[::-1]
        body.append(("stroke", [tuple(q) for q in p]))
    for j in list(junctions) + contacts:
        body.append(("joint", tuple(j)))
    return body


def stroke_widths(img, raster):
    """Ink thickness (font units) sampled along the skeleton: returns an array of
    (x, y, width, local_direction) rows; direction 'h', 'v' or None."""
    dist = ndimage.distance_transform_edt(img)
    skel = skeletonize(img)
    rr, cc = np.nonzero(skel)
    if len(rr) == 0:
        return np.zeros((0, 3)), []
    w = 2.0 * dist[rr, cc] / raster.px
    xy = raster.to_units(np.stack([rr, cc], axis=1).astype(float))
    # local direction from the skeleton neighbourhood (5 px window)
    dirs = []
    sk = skel.astype(np.uint8)
    for r, c in zip(rr, cc):
        win = sk[max(0, r - 3):r + 4, max(0, c - 3):c + 4]
        ys, xs = np.nonzero(win)
        if len(xs) < 3:
            dirs.append(None)
            continue
        dx, dy = np.ptp(xs), np.ptp(ys)
        dirs.append("h" if dx > 2.2 * dy else ("v" if dy > 2.2 * dx else None))
    return np.column_stack([xy, w]), dirs
