"""Vietnamese specimen PDF for Gemunu Libre Game and Dosis Game, drawn like
Unity's legacy UI Text (see legacy_specimen.py), plus close-ups of the new marks.

    python tools/vn_specimen.py FONTDIR translations.csv OUT.pdf
"""
import csv
import os
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from legacy_specimen import render_block, page  # noqa: E402

ALPHA = ("AĂÂBCDĐEÊGHIKLMNOÔƠPQRSTUƯVXY\naăâbcdđeêghiklmnoôơpqrstuưvxy\n"
         "à á ả ã ạ  ằ ắ ẳ ẵ ặ  ầ ấ ẩ ẫ ậ  è é ẻ ẽ ẹ  ề ế ể ễ ệ  ì í ỉ ĩ ị\n"
         "ò ó ỏ õ ọ  ồ ố ổ ỗ ộ  ờ ớ ở ỡ ợ  ù ú ủ ũ ụ  ừ ứ ử ữ ự  ỳ ý ỷ ỹ ỵ\n"
         "ẰẮẲẴẶ ẦẤẨẪẬ ỀẾỂỄỆ ỒỐỔỖỘ ỜỚỞỠỢ ỪỨỬỮỰ ỲÝỶỸỴ ĨŨ  100.000 ₫")
HEAD = "TIẾNG VIỆT: ĐƯỜNG PHỐ, NGƯỜI XEM, NHỮNG CHỮ HOA CÓ DẤU — Ở ĐÂU?"


def main():
    fontdir, csv_path, out = sys.argv[1:4]
    rows = {r["key"]: r for r in csv.DictReader(open(csv_path, encoding="utf-8-sig"))}
    brief = rows["mission.brief.1"]["vi"] + "\n" + rows["mission.brief.2"]["vi"]
    cards = "\n".join(rows[k]["vi"] for k in ("card.rule.damage_front", "card.rule.protected", "card.flavor.theseus",
                                              "card.rule.discard_random", "card.rule.uses_action",
                                              "card.rule.damage_all", "card.cost.actions"))
    lab = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 18)
    lab.path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    W = 1380
    pages = []
    fams = [("Gemunu Libre Game", os.path.join(fontdir, "gemunu", "GemunuLibreGame-{}.ttf")),
            ("Dosis Game", os.path.join(fontdir, "dosis", "DosisGame-{}.ttf"))]
    for fam, pat in fams:
        blocks = []
        for w in ("ExtraLight", "Regular", "ExtraBold"):
            p = pat.format(w)
            blocks.append((f"{fam} {w} — heading 44 px", render_block(p, 44, HEAD, W)))
            blocks.append((f"{fam} {w} — briefing 26 px", render_block(p, 26, brief, W)))
        pages.append(page(blocks, f"{fam}: Vietnamese, as Unity's legacy UI Text draws it (FreeType, no kerning)", lab))
        blocks = []
        for w in ("ExtraLight", "Regular", "ExtraBold"):
            p = pat.format(w)
            blocks.append((f"{fam} {w} — alphabet 40 px", render_block(p, 40, ALPHA, W)))
            blocks.append((f"{fam} {w} — cards 28 px", render_block(p, 28, cards, W)))
        pages.append(page(blocks, f"{fam}: alphabet and card texts (legacy UI Text rendering)", lab))
    # close-ups of the new Gemunu marks next to the font's own
    blocks = []
    g = os.path.join(fontdir, "gemunu", "GemunuLibreGame-{}.ttf")
    for w in ("ExtraLight", "Regular", "ExtraBold"):
        blocks.append((f"Gemunu {w}: the font's own ? and marks, then the new hook, horn, dot below and stacks",
                       render_block(g.format(w), 120, "? á â ă ả ơ ư ạ ỵ ẩ ẳ Ẫ Ở Ự", W)))
    blocks.append(("hook = Gemunu's own question mark in small · horn = the top stroke turning up with Gemunu's "
                   "rounded corner · dot below = Gemunu's square dot", Image.new("L", (10, 10), 255)))
    pages.append(page(blocks, "New marks in Gemunu Libre Game", lab))
    pages = [p.convert("RGB") for p in pages]
    pages[0].save(out, save_all=True, append_images=pages[1:], resolution=150)
    for i, p in enumerate(pages):
        p.save(out.replace(".pdf", f"-p{i + 1}.png"))
    print("saved", out, len(pages), "pages")


if __name__ == "__main__":
    main()
