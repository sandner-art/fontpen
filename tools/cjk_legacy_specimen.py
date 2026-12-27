"""Japanese, Chinese and Korean game text drawn the way Unity's legacy UI Text
draws it with the per-language font switch: the Text's font is the CJK font,
its importer Font Names list points to the Gemunu of the same weight, which
supplies Latin letters, digits, spaces and Western punctuation.

    python tools/cjk_legacy_specimen.py CJKDIR GEMUNUDIR translations.csv OUT.pdf
"""
import csv
import os
import sys

from PIL import Image, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from legacy_specimen import render_block, page  # noqa: E402

LANGS = [("ko", "kr", "KR", "Korean", ["Light", "Regular", "Bold"]),
         ("ja", "jp", "JP", "Japanese", ["Regular", "Bold"]),
         ("zh-Hans", "sc", "SC", "Simplified Chinese", ["Regular", "Bold"])]
KEYS = ["mission.brief.1", "mission.brief.2", "card.rule.damage_front", "card.rule.protected",
        "card.flavor.theseus", "card.rule.discard_random", "card.rule.uses_action",
        "card.rule.damage_all", "card.cost.actions"]


def main():
    cjkdir, gemdir, csv_path, out = sys.argv[1:5]
    rows = {r["key"]: r for r in csv.DictReader(open(csv_path, encoding="utf-8-sig"))}
    lab = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 18)
    lab.path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    W = 1380
    pages = []
    for lang, sub, tag, label, weights in LANGS:
        if lang not in next(iter(rows.values())):
            continue
        text = "\n".join(rows[k][lang] for k in KEYS)
        blocks = []
        for w in weights:
            prim = os.path.join(cjkdir, sub, f"GemunuGame{tag}-{w}.ttf")
            gem = os.path.join(gemdir, f"GemunuLibreGame-{w}.ttf")
            fb_name = "Gemunu Libre Game" + ("" if w in ("Regular", "Bold") else " " + w)
            blocks.append((f"Text font GemunuGame{tag}-{w}, Font Names: \"{fb_name}\" — 26 px",
                           render_block(prim, 26, text, W, fallbacks=[gem], anywhere=(lang != "ko"))))
        pages.append(page(blocks, f"{label}: legacy UI Text with the font switched per language", lab))
    pages = [p.convert("RGB") for p in pages]
    pages[0].save(out, save_all=True, append_images=pages[1:], resolution=150)
    for i, p in enumerate(pages):
        p.save(out.replace(".pdf", f"-p{i + 1}.png"))
    print("saved", out, len(pages), "pages")


if __name__ == "__main__":
    main()
