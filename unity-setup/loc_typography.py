"""Line-break typography for localisation files, before the text goes into Unity.

Inserts no-break spaces where a line must not break, per language:

  cs, sk      one-letter words (a i k o s u v z) stay with the next word
  pl          one-letter words (a i o u w z) stay with the next word
  ru, uk, be  one-letter words (а в и к о с у я / а в з і й о у я / а в з і й у) stay
              with the next word
  all of these: a dash never starts a line ("slovo – slovo" -> "slovo – slovo")
  fr          narrow no-break space before ; : ! ? » and after « (where there is a space)
  every Latin/Cyrillic language and Vietnamese: a number or {placeholder} stays
              with the next word ("3 akce", "{0} zranění", "3 hành động"), digit
              groups stay together ("1 000", "100 000 ₫")
  vi          Vietnamese breaks at any space (one syllable per word); only the
              number rule above applies
  ko          Korean wraps at spaces: only the number rule (피해를 1 줍니다) and NFC
  ja, zh      nothing: TextMeshPro's line-breaking files handle Japanese/Chinese

Every language except ja/zh is also normalised to Unicode NFC: each Vietnamese
letter (and every other accented letter) becomes one precomposed character.
Unity's legacy UI Text does no shaping, so a letter typed as base + combining
marks (as some keyboards and editors produce) would show its marks misplaced.

Markup is left alone: <rich text tags>, {placeholders}, %s / %d, \\n.
Both TextMeshPro and the legacy UI Text keep words joined by U+00A0 on one line;
TextMeshPro also keeps U+202F and U+2011 (no-break hyphen) unbroken.

usage:
  loc_typography.py IN.csv OUT.csv            # CSV/TSV, one column per language (header = code or name)
  loc_typography.py IN.json OUT.json --lang cs
  loc_typography.py IN.txt OUT.txt --lang pl  # any other text file, whole file
  loc_typography.py --text "Jdu v lese a k řece – 3 akce" --lang cs
"""
import argparse
import csv
import io
import json
import re
import sys
import unicodedata

NBSP, NNBSP = " ", " "
ONE_LETTER = {
    "cs": "aikosuvz", "sk": "aikosuvz", "pl": "aiouwz",
    "ru": "авикосуя", "uk": "авзійоуя", "be": "авзійуя",
}
DASH_LANGS = {"cs", "sk", "pl", "ru", "uk", "be", "fr"}
CJK = {"ja", "zh", "zh-hans", "zh-hant", "ko"}
NAMES = {"czech": "cs", "čeština": "cs", "slovak": "sk", "polish": "pl", "polski": "pl", "russian": "ru",
         "ukrainian": "uk", "belarusian": "be", "french": "fr", "german": "de", "spanish": "es",
         "italian": "it", "portuguese": "pt", "english": "en", "japanese": "ja", "chinese": "zh",
         "korean": "ko", "romanian": "ro", "hungarian": "hu", "dutch": "nl",
         "vietnamese": "vi", "tiếng việt": "vi"}

PROTECT = re.compile(r"<[^<>]{1,200}>|\{[^{}]{0,80}\}|%(?:\d+\$)?[-+ 0#]*\d*(?:\.\d+)?[sdifxXeEgGc@]|\\[nrt]")
LEFT = r"(?:^|(?<=[\s „«(\"'‘“—–‑]))"     # start of a word


def norm_lang(code):
    c = code.strip().lower().replace("_", "-")
    c = NAMES.get(c, c)
    if c.startswith("zh"):
        return c
    return c.split("-")[0]


def fix(text, lang):
    lang = norm_lang(lang)
    if not text:
        return text
    if not lang.startswith(("ja", "zh")):
        text = unicodedata.normalize("NFC", text)
    if lang.startswith(("ja", "zh")):
        return text
    # protect markup: tags become  (neutral), placeholders/format codes  (number-like)
    saved = []

    def keep(m):
        saved.append(m.group(0))
        tok = m.group(0)
        return "" if tok.startswith("{") or tok.startswith("%") else ""
    s = PROTECT.sub(keep, text)
    if lang in ONE_LETTER:
        letters = ONE_LETTER[lang] + ONE_LETTER[lang].upper()
        pat = re.compile(LEFT + f"([{letters}]) ")
        for _ in range(3):                                 # "a v lese": both words
            s = pat.sub(lambda m: m.group(1) + NBSP, s)
    if lang in DASH_LANGS:
        s = re.sub(r" ([–—])", NBSP + r"\1", s)
    sep = NNBSP if lang == "fr" else NBSP
    s = re.sub(r"(\d) (?=\d{3}(?!\d))", r"\1" + sep, s)          # 1 000
    s = re.sub(r"([\d]) (?=[^\W\d_])", r"\1" + NBSP, s)     # 3 akce, {0} zranění
    s = re.sub(r"([\d]) (?=[%‰₫€$£¥₽₴])", r"\1" + NBSP, s)   # 10 %, 100 000 ₫, 5 €
    if lang == "fr":
        s = re.sub(r"[  ]([;:!?»])", NNBSP + r"\1", s)
        s = re.sub(r"«[  ]", "«" + NNBSP, s)
    it = iter(saved)
    return re.sub("[]", lambda m: next(it), s)


def process_csv(text, delim, langs):
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    if not rows:
        return text, 0
    head = rows[0]
    cols = {i: norm_lang(h) for i, h in enumerate(head)
            if norm_lang(h) in ONE_LETTER or norm_lang(h) in DASH_LANGS or len(norm_lang(h)) == 2}
    if langs:
        cols = {i: l for i, l in cols.items() if l in langs}
    n = 0
    for r in rows[1:]:
        for i, l in cols.items():
            if i < len(r):
                new = fix(r[i], l)
                n += new != r[i]
                r[i] = new
    out = io.StringIO()
    csv.writer(out, delimiter=delim, lineterminator="\n").writerows(rows)
    return out.getvalue(), n


def process_json(data, lang):
    count = [0]

    def walk(v):
        if isinstance(v, str):
            new = fix(v, lang)
            count[0] += new != v
            return new
        if isinstance(v, dict):
            return {k: walk(x) for k, x in v.items()}
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v
    return walk(data), count[0]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inp", nargs="?")
    ap.add_argument("out", nargs="?")
    ap.add_argument("--lang", help="language of a single-language file")
    ap.add_argument("--langs", default="", help="CSV: only these columns")
    ap.add_argument("--text")
    a = ap.parse_args()
    if a.text is not None:
        print(fix(a.text, a.lang or "cs").replace(NBSP, "⍽").replace(NNBSP, "·"))
        return
    if not a.inp or not a.out:
        sys.exit("give IN and OUT files (or --text)")
    raw = open(a.inp, "rb").read()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    ext = a.inp.lower().rsplit(".", 1)[-1]
    if ext in ("csv", "tsv"):
        langs = {norm_lang(x) for x in a.langs.split(",") if x}
        result, n = process_csv(text, "\t" if ext == "tsv" else ",", langs)
    elif ext == "json":
        if not a.lang:
            sys.exit("--lang needed for JSON")
        data, n = process_json(json.loads(text), a.lang)
        result = json.dumps(data, ensure_ascii=False, indent=2)
    else:
        if not a.lang:
            sys.exit("--lang needed")
        result = fix(text, a.lang)
        n = int(result != text)
    with open(a.out, "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as fh:
        fh.write(result)
    print(f"{a.out}: {n} strings changed")


if __name__ == "__main__":
    main()
