"""Credits for modified OFL fonts: keep the original notices word for word, say
who made the modifications.

    python tools/set_credits.py --author sandner-art --year 2026 font.ttf [...]

* name ID 0 (copyright) and 7 (trademark): the original text. Renaming a family
  ("Gemunu Libre" -> "Gemunu Libre Game") must not rewrite these: the OFL asks for
  the original copyright notice to be kept, and a trademark line naming the new
  family would claim something nobody registered. Earlier builds did rewrite them;
  this puts the original wording back and adds one line for the modifications.
* name ID 8 (manufacturer): the author of the modified version. ID 9 (designer):
  the original designers, plus the author for the modifications.
* OS/2 achVendID: "NONE" instead of the original foundry's registered vendor ID
  (also in name ID 3); name ID 11 (the foundry's URL) removed.
"""
import argparse
import re

from fontTools.ttLib import TTFont

# family renames done by the game builds: new name -> original name
RENAMES = {"Gemunu Libre Game": "Gemunu Libre", "Dosis Game": "Dosis"}


def set_credits(font, author, year):
    name, os2 = font["name"], font["OS/2"]
    old_vendor = os2.achVendID.strip()
    for rec in list(name.names):
        if rec.nameID in (0, 7):
            s = rec.toUnicode()
            for new, old in RENAMES.items():
                s = s.replace(f"The {new} Project Authors", f"The {old} Project Authors")
                s = s.replace(f"{new} is a trademark", f"{old} is a trademark")
            s = re.sub(r"\s*Modifications copyright \d{4} [^.]+\.$", "", s)
            if rec.nameID == 0:
                s = s.rstrip() + ("" if s.rstrip().endswith(".") else ".") + f" Modifications copyright {year} {author}."
            rec.string = s
        elif rec.nameID == 3 and old_vendor and old_vendor != "NONE":
            rec.string = re.sub(rf"(^|;){re.escape(old_vendor)}(;|$)", r"\1NONE\2", rec.toUnicode())
    designer = name.getDebugName(9) or ""
    designer = re.sub(r";?\s*modifications: .*$", "", designer).strip()
    for nid, val in ((8, author), (9, (designer + "; " if designer else "") + f"modifications: {author}")):
        name.removeNames(nameID=nid)
        name.setName(val, nid, 3, 1, 0x409)
    name.removeNames(nameID=11)
    os2.achVendID = "NONE"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("fonts", nargs="+")
    ap.add_argument("--author", default="sandner-art")
    ap.add_argument("--year", default="2026")
    a = ap.parse_args()
    for p in a.fonts:
        f = TTFont(p)
        set_credits(f, a.author, a.year)
        f.save(p)
    f = TTFont(a.fonts[0])
    n = f["name"]
    print(f"{len(a.fonts)} fonts; e.g. {a.fonts[0].split('/')[-1]}:")
    for i in (0, 3, 7, 8, 9):
        if n.getDebugName(i):
            print(f"  {i}: {n.getDebugName(i)}")
    print("  vendor:", f["OS/2"].achVendID)


if __name__ == "__main__":
    main()
