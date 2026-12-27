"""Fit per-glyph spacing metrics (ink width, side bearings) as linear functions of
the vertical stem width `sv`, from static instances of a reference font.

Only metrics are read here (proportions and spacing), never outlines.

usage: fit_metrics.py CHARS sv1:font1.ttf sv2:font2.ttf ...
"""
import sys
from fontTools.ttLib import TTFont
from fontTools.pens.boundsPen import BoundsPen


def linfit(xs, ys):
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx if sxx else 0.0
    return my - b * mx, b


def fmt(a, b):
    return f"{a:.0f}{b:+.3f}*sv".replace("+-", "-")


def main():
    chars = sys.argv[1]
    refs = []
    for arg in sys.argv[2:]:
        sv, path = arg.split(":", 1)
        refs.append((float(sv), TTFont(path)))
    for ch in chars:
        sv_list, W, L, R = [], [], [], []
        for sv, f in refs:
            gs = f.getGlyphSet()
            name = f.getBestCmap()[ord(ch)]
            bp = BoundsPen(gs)
            gs[name].draw(bp)
            xmin, _, xmax, _ = bp.bounds
            sv_list.append(sv)
            W.append(xmax - xmin)
            L.append(xmin)
            R.append(gs[name].width - xmax)
        print(f"{ch}  w={fmt(*linfit(sv_list, W))}  lsb={fmt(*linfit(sv_list, L))}  rsb={fmt(*linfit(sv_list, R))}")


if __name__ == "__main__":
    main()
