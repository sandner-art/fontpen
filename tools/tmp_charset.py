"""Build TextMeshPro character lists from localisation files.

Reads every character used in your localisation files (CSV/TSV, JSON, PO,
XLIFF/XML, YAML, .strings, plain text — anything UTF-8/UTF-16), adds a base set
for the language, removes what the primary (Latin) font already covers, and
writes one text file per language for the Font Asset Creator
("Character Set: Characters from File").

usage:
  tmp_charset.py OUT_DIR FILE_OR_DIR [...] --lang ja [--column ja] [--base common]
                 [--exclude-font GemunuLibreGame-Regular.ttf] [--check-font GemunuGameJP-Regular.ttf]
                 [--point-size 48 --padding 5]

  --lang      ja | zh-Hans | zh-Hant | ko (sets the output name and base set)
  --column    for CSV/TSV with one column per language: only read that column
              (header name, e.g. "ja" or "Japanese"); other files are read whole
  --base      none   : only the characters found
              common : + ASCII, CJK punctuation, full-width forms, kana (ja) or
                       the 2,350 KS X 1001 Hangul (ko)               [default]
              level1 : common + JIS level 1 kanji (2,965) / GB2312 level 1
                       (3,755) / Big5 level 1 (5,401) — a safe static set for
                       text that is not known in advance
  --exclude-font  drop characters this font has (put the Latin primary here)
  --check-font    report characters this font lacks (the CJK font)

Output: OUT_DIR/chars_<lang>.txt plus a short report with the atlas estimate.
"""
import argparse
import csv
import io
import json
import os
import re
import sys

TEXT_EXT = {".csv", ".tsv", ".json", ".po", ".pot", ".xliff", ".xlf", ".xml", ".yaml", ".yml",
            ".strings", ".txt", ".resx", ".asset", ".md", ".lua", ".ini", ".properties"}


def read_text(path):
    raw = open(path, "rb").read()
    for bom, enc in ((b"\xef\xbb\xbf", "utf-8-sig"), (b"\xff\xfe", "utf-16"), (b"\xfe\xff", "utf-16")):
        if raw.startswith(bom):
            return raw.decode(enc)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("utf-16", errors="replace")


def strings_from(path, column):
    text = read_text(path)
    ext = os.path.splitext(path)[1].lower()
    if ext in (".csv", ".tsv") and column:
        rows = list(csv.reader(io.StringIO(text), delimiter="\t" if ext == ".tsv" else ","))
        if not rows:
            return []
        head = [h.strip().lower() for h in rows[0]]
        if column.lower() not in head:
            sys.exit(f"{path}: no column '{column}' (columns: {', '.join(rows[0])})")
        i = head.index(column.lower())
        return [r[i] for r in rows[1:] if len(r) > i]
    if ext == ".json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return [text]
        out = []

        def walk(v):
            if isinstance(v, str):
                out.append(v)
            elif isinstance(v, dict):
                for x in v.values():
                    walk(x)
            elif isinstance(v, list):
                for x in v:
                    walk(x)
        walk(data)
        return out
    if ext in (".po", ".pot"):
        return re.findall(r'^msgstr(?:\[\d+\])?\s+"(.*)"', text, re.M) + re.findall(r'^"(.*)"', text, re.M)
    return [text]


def strip_markup(s):
    s = re.sub(r"<[^<>]{1,80}>", "", s)          # rich-text tags <b>, <color=#fff>, <sprite=3>
    s = re.sub(r"\\[nrt]", " ", s)                # escaped newlines/tabs
    s = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), s)
    return s


def dbcs(codec, rows, trail=range(0xA1, 0xFF)):
    out = set()
    for r in rows:
        for t in trail:
            try:
                ch = bytes([0xA0 + r, t]).decode(codec)
            except Exception:
                continue
            if len(ch) == 1:
                out.add(ord(ch))
    return out


def big5_level1():
    out = set()
    for lead in range(0xA4, 0xC7):
        for t in list(range(0x40, 0x7F)) + list(range(0xA1, 0xFF)):
            try:
                ch = bytes([lead, t]).decode("big5")
            except Exception:
                continue
            if len(ch) == 1:
                out.add(ord(ch))
    return out


PUNCT = "　、。〃々〆〇〈〉《》「」『』【】〒〔〕〖〗〘〙〜〝〞〟・…‥—―‘’“”"


def encodable(ch, codec):
    try:
        ch.encode(codec)
        return True
    except UnicodeEncodeError:
        return False


def base_set(lang, level):
    if level == "none":
        return set()
    codec = {"ja": "euc_jp", "zh-Hans": "gb2312", "zh-Hant": "big5", "ko": "euc_kr"}[lang]
    s = set(range(0x20, 0x7F)) | {cp for cp in set(range(0xFF01, 0xFF5F)) | {ord(c) for c in PUNCT}
                                  if encodable(chr(cp), codec)}
    if lang == "ja":
        s |= dbcs("euc_jp", (1, 4, 5))          # JIS X 0208 symbols, hiragana, katakana
        if level == "level1":
            s |= dbcs("euc_jp", range(16, 48))
    elif lang == "zh-Hans" and level == "level1":
        s |= dbcs("gb2312", range(16, 56))
    elif lang == "zh-Hant" and level == "level1":
        s |= big5_level1()
    elif lang == "ko":
        s |= {cp for cp in dbcs("euc_kr", range(16, 41)) if 0xAC00 <= cp <= 0xD7A3}
        s |= set(range(0x3131, 0x3164))
    return s


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("outdir")
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("--lang", required=True, choices=["ja", "zh-Hans", "zh-Hant", "ko"])
    ap.add_argument("--column")
    ap.add_argument("--base", default="common", choices=["none", "common", "level1"])
    ap.add_argument("--exclude-font")
    ap.add_argument("--check-font")
    ap.add_argument("--point-size", type=int, default=48, help="sampling point size you plan to use")
    ap.add_argument("--padding", type=int, default=5)
    a = ap.parse_args()

    files = []
    for p in a.inputs:
        if os.path.isdir(p):
            for root, _, names in os.walk(p):
                if os.path.abspath(root).startswith(os.path.abspath(a.outdir)):
                    continue
                files += [os.path.join(root, n) for n in names
                          if os.path.splitext(n)[1].lower() in TEXT_EXT and not n.startswith("chars_")]
        else:
            files.append(p)
    used = set()
    for f in files:
        for s in strings_from(f, a.column):
            used |= {ord(c) for c in strip_markup(s)}
    used = {c for c in used if c >= 0x20 and not (0xD800 <= c <= 0xDFFF) and c not in (0xFEFF, 0x200B, 0x200D)}
    chars = used | base_set(a.lang, a.base)

    excluded = 0
    if a.exclude_font:
        from fontTools.ttLib import TTFont
        latin = set(TTFont(a.exclude_font).getBestCmap())
        excluded = len(chars & latin)
        chars -= latin
        chars.discard(0x20)
    missing = []
    if a.check_font:
        from fontTools.ttLib import TTFont
        cjk = set(TTFont(a.check_font).getBestCmap())
        missing = sorted(c for c in chars if c not in cjk and c > 0x7F)

    os.makedirs(a.outdir, exist_ok=True)
    out = os.path.join(a.outdir, f"chars_{a.lang}.txt")
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("".join(chr(c) for c in sorted(chars)))
    cell = a.point_size + 2 * a.padding
    per = {size: (size // cell) ** 2 for size in (1024, 2048, 4096)}
    print(f"{out}: {len(chars)} characters ({len(used)} found in {len(files)} files, base '{a.base}', "
          f"{excluded} left to the primary font)")
    print(f"atlas estimate at {a.point_size} pt + {a.padding} padding: "
          + ", ".join(f"{size}²: {per[size]} chars/page → {-(-len(chars) // per[size])} page(s)" for size in per))
    if a.check_font:
        if missing:
            print(f"{len(missing)} characters not in {os.path.basename(a.check_font)} "
                  f"(they will come from the next fallback): " + "".join(chr(c) for c in missing[:200]))
        else:
            print(f"all characters are in {os.path.basename(a.check_font)}")


if __name__ == "__main__":
    main()
