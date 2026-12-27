"""Make every weight of a static family unambiguous for Unity (and Windows).

Unity reads fonts through FreeType. FreeType's family name is name ID 16 when
it exists, so with the usual naming all seven weights of a family come out as
ONE family ("Gemunu Game JP") told apart only by the bold flag. Then:
  * the legacy Text's "Font Names" fallback cannot point to one weight (all 7
    files answer to the same name), and
  * Font Style Bold finds the Bold file only if it carries the bold flag
    (OS/2 fsSelection bit 5, head.macStyle bit 0).

This script:
  * Bold: fsSelection BOLD (not REGULAR), macStyle bold; every other weight:
    fsSelection REGULAR, macStyle 0 (no italic in these families)
  * removes name IDs 16/17, so FreeType's family is name ID 1: "Family" for
    Regular and Bold (the style-linked pair), "Family Light", "Family ExtraBold"…
    for the others. Each file is then exactly one family + style in Unity.
    (Design apps then list those weights as separate families, as older
    Windows fonts do.)
  * USE_TYPO_METRICS when the typo metrics equal hhea; PANOSE weight from
    usWeightClass; Windows code page bit for JP/SC/TC/KR families

    python tools/fix_style_names.py font.ttf [...]          (in place)
    python tools/fix_style_names.py --check font.ttf [...]  (report only)
"""
import sys

from fontTools.ttLib import TTFont

PANOSE_WEIGHT = {100: 2, 200: 3, 300: 4, 400: 5, 500: 6, 600: 7, 700: 8, 800: 9, 900: 10}
CODEPAGE = {" JP": 17, " SC": 18, " KR": 19, " TC": 20}
RIBBI = ("Regular", "Bold")


def style_of(font):
    n = font["name"]
    return n.getDebugName(17) or n.getDebugName(2) or "Regular"


def fix(font):
    name, os2, head = font["name"], font["OS/2"], font["head"]
    style = style_of(font)
    family = name.getDebugName(16) or name.getDebugName(1)
    if style not in RIBBI and family and not (name.getDebugName(1) or "").endswith(" " + style):
        name.removeNames(nameID=1)
        name.setName(f"{family} {style}", 1, 3, 1, 0x409)
    if style not in RIBBI:
        name.removeNames(nameID=2)
        name.setName("Regular", 2, 3, 1, 0x409)
    name.removeNames(nameID=16)
    name.removeNames(nameID=17)
    bold = style == "Bold"
    fs = os2.fsSelection & ~(0x0001 | 0x0020 | 0x0040 | 0x0200)
    fs |= 0x0020 if bold else 0x0040
    if os2.version >= 4 and (os2.sTypoAscender, os2.sTypoDescender, os2.sTypoLineGap) == \
            (font["hhea"].ascent, font["hhea"].descent, font["hhea"].lineGap):
        fs |= 0x0080
    os2.fsSelection = fs
    head.macStyle = (head.macStyle & ~0x0003) | (0x0001 if bold else 0)
    if os2.panose.bFamilyType == 2 and os2.usWeightClass in PANOSE_WEIGHT:
        os2.panose.bWeight = PANOSE_WEIGHT[os2.usWeightClass]
    for tag, bit in CODEPAGE.items():
        if (family or "").endswith(tag):
            os2.ulCodePageRange1 |= 1 << bit
    return style, bold


def describe(path):
    import freetype
    f = freetype.Face(path)
    bold = bool(f.style_flags & freetype.FT_STYLE_FLAG_BOLD)
    return f.family_name.decode(), f.style_name.decode(), bold


def main():
    args = sys.argv[1:]
    check = "--check" in args
    paths = [a for a in args if a != "--check"]
    if not check:
        for p in paths:
            f = TTFont(p)
            fix(f)
            f.save(p)
    seen = {}
    for p in paths:
        fam, sty, bold = describe(p)
        key = (fam, bold)
        seen.setdefault(key, []).append(p)
        print(f"{p.split('/')[-1]:34s} Unity/FreeType family={fam!r:32s} style={sty!r:12s} bold flag={bold}")
    clashes = {k: v for k, v in seen.items() if len(v) > 1}
    print("each file is a unique family + bold flag:", "yes" if not clashes else f"NO {clashes}")


if __name__ == "__main__":
    main()
