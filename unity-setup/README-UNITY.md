# Unity setup: fonts, fallbacks and line breaking per language

Everything here works with the **legacy UI Text** (`UnityEngine.UI.Text`) and with **TextMesh Pro**.
Section 2 is for the legacy Text, section 3 for TextMesh Pro.

## 1. Which files go into the project

| Folder in Assets | Files | Needed for |
|---|---|---|
| Fonts/Gemunu | `GemunuLibreGame-<weight>.ttf` | all European languages and Vietnamese: Latin, Cyrillic and Vietnamese in one file |
| Fonts/Dosis | `DosisGame-<weight>.ttf` | the same, Dosis style |
| Fonts/CJK | `GemunuGameJP-<weight>.ttf` | Japanese |
| | `GemunuGameSC-<weight>.ttf` | Simplified Chinese (mainland China; if you ship one Chinese, this one) |
| | `GemunuGameTC-<weight>.ttf` | Traditional Chinese (Taiwan, Hong Kong), only if you ship it |
| | `GemunuGameKR-<weight>.ttf` | Korean, only if you ship it |
| Scripts | `LegacyFontSwitcher.cs`, `LegacyFontRole.cs`, `LocTypography.cs` | legacy Text: font per language, no-break spaces and NFC at runtime |
| | `CjkFallbackSwitcher.cs` | TextMesh Pro only: fallback chain per language |
| TextMesh Pro settings | `LineBreaking Leading Characters.txt`, `LineBreaking Following Characters.txt` | TextMesh Pro only: Japanese / Chinese line breaks |

Import only the weights you use. The CJK fonts serve both Gemunu and Dosis.

## 2. Legacy UI Text

### Import settings (every font file)

* **Character: Dynamic**, **Include Font Data: on** (needed on WebGL and consoles, which have no
  system fonts), Rendering Mode: Smooth. Font Size in the importer does not matter for dynamic fonts.
* Gemunu and Dosis files need **no fallback**: every European letter and all of Vietnamese is in the file.

### Font per language

A legacy Text has one font and falls back only through that font's importer **Font Names** list.
Japanese, Simplified and Traditional Chinese share most code points but draw them differently, so
the font itself is switched per language (`LegacyFontSwitcher` + `LegacyFontRole` do this):

| Game language | Text font | Font Names in that font's importer |
|---|---|---|
| English, Czech, Polish, Russian, Ukrainian, French, Spanish, German, Vietnamese… | `GemunuLibreGame-<weight>` (or Dosis) | — |
| Japanese | `GemunuGameJP-<weight>` | its own name, then the Gemunu of the same weight (Latin letters, digits, spaces, Western punctuation; the CJK fonts have no ASCII) |
| Simplified / Traditional Chinese | `GemunuGameSC-` / `GemunuGameTC-<weight>` | the same |
| Korean | `GemunuGameKR-<weight>` | the same |

Font Names are family names, as Unity reads them through FreeType. Every file is one family +
style (fixed in the 2026-12 build; before, all seven weights answered to one name and the CJK Bold
files were not flagged bold):

| Files | Family name to type | Note |
|---|---|---|
| `…-Regular`, `…-Bold` | `Gemunu Libre Game`, `Dosis Game`, `Gemunu Game JP`, `Gemunu Game SC`, `Gemunu Game TC`, `Gemunu Game KR` | the style-linked pair: Font Style Bold on a Regular Text uses the Bold file |
| `…-ExtraLight`, `…-Light`, `…-Medium`, `…-SemiBold`, `…-ExtraBold` | the family + the weight, e.g. `Gemunu Libre Game Light`, `Gemunu Game KR ExtraBold` | no Bold partner: assign the heavier file directly instead of Font Style Bold |

In a CJK font's importer keep its own name first (Unity fills it in; it is how Bold style finds the
Bold file) and add the Gemunu after a comma, e.g. `Gemunu Game KR, Gemunu Libre Game` or
`Gemunu Game KR Light, Gemunu Libre Game Light`. Then check that *References to other fonts in
project* lists exactly the files you meant. If it stays empty, edit the Font Names field once more
(add and remove a trailing comma) so the importer refreshes it.

Script setup: one `LegacyFontSwitcher` in the first scene; per role (e.g. `gemunu-regular`) a font for
`default` and one per CJK language; a `LegacyFontRole` on every Text; on language change call
`LegacyFontSwitcher.SetLanguage("ja")`.

### What the legacy Text does not do, and how the fonts and scripts cover it

| Legacy Text limitation | Covered by |
|---|---|
| **No kerning** (it ignores the kern table and GPOS) | The fonts are spaced to work without kerning: every letter pair that occurs in Vietnamese words (6,687 pairs, lower case, capitals, capitalised) was checked in every weight with kerning off: no collisions. Where a mark would have touched a neighbour, that letter got a slightly wider advance on that side (Gemunu: ĩ; Dosis: ĩ and the ư/Ư family, in Bold and ExtraBold also đ and ì). The one touching pair left is Dosis ExtraBold's own K+A (by 1/1000 em, as in the original). Latin and Cyrillic text simply looks a little looser than with kerning, as before. |
| **No shaping**: a letter written as base + combining marks shows its marks misplaced | Use precomposed text (Unicode **NFC**), where every Vietnamese letter is one character. `loc_typography.py` normalises the localisation files; `LocTypography.Fix()` and `LocTypography.Nfc()` do it at runtime. For player input, call `LocTypography.Nfc(input.text)` in the InputField's `onEndEdit` (not while typing: it would disturb the keyboard's composition). |
| No Japanese/Chinese line-breaking rules (a line may start with 。、」) | Keep CJK strings short in legacy Text, or put line breaks into the translation by hand; TextMesh Pro handles it with the two LineBreaking files. |
| Breaks lines only at spaces, keeps U+00A0 | `loc_typography.py` / `LocTypography.Fix()` put U+00A0 where a line must not break (section 4). |

**Tall stacked capitals.** Vietnamese capitals with two marks (Ẫ, Ắ, Ể…) are taller than any other
letter. Gemunu keeps them under its ascender line up to Medium; SemiBold to ExtraBold go up to 70 units
above it (7% of the font size), Dosis's own capitals up to 96. The legacy Text does not clip them,
but a RectMask2D or Mask does: leave that much padding at the top of masked boxes, and use
Line Spacing 1.1 for multi-line all-caps Vietnamese in the heavier weights.

## 3. TextMesh Pro

* Gemunu / Dosis: one font asset per weight, **Get Kerning Pairs** on (the fonts have kerning in a
  legacy `kern` table and in GPOS, both with the same values). Characters from your localisation files
  (`tmp_charset.py`) or the ranges
  `20-7E,A0-17F,1A0-1A1,1AF-1B0,300-303,306,309,31B,323,400-45F,1EA0-1EF9,2010-2026,2116,20AB,20AC,20BD,202F`
  (the Vietnamese parts: 1A0-1B0, 300-323, 1EA0-1EF9, 20AB).
* CJK: per language and weight, a static asset with the game's characters + a dynamic asset of the
  same font for player-typed text (details in the CJK README).
* Fallback list of each Gemunu/Dosis weight asset: only the CJK assets of the current game language,
  switched by `CjkFallbackSwitcher` (Japanese and Chinese must never both be first).
* Bold: TextMeshPro ignores the files' bold flags. Fill each Regular asset's *Font Weights* table
  (700 → the Bold asset, other weights as you use them), on the Gemunu/Dosis assets and on the CJK
  Regular assets; otherwise `<b>` is faux bold.
* Text should still be NFC (TextMesh Pro positions combining marks only with mark data, and only in
  recent versions).

## 4. Line breaking and other language rules

| Language | What matters | How it is handled |
|---|---|---|
| Czech, Slovak | one-letter words (a i k o s u v z) must not end a line; a number stays with its noun (3 akce); a dash never starts a line | no-break spaces: `loc_typography.py` on the localisation files, or `LocTypography.Fix(text, "cs")` at runtime |
| Polish | one-letter words (a i o u w z) must not end a line; numbers + nouns; dashes | same |
| Russian, Ukrainian, Belarusian | short words (в к с у и а о я / і й з) should not end a line; a dash never starts a line; numbers + nouns; Ukrainian apostrophe: use ’ or ʼ (both in the fonts), not ' | same |
| French | space before ; : ! ? » and after « must not break: narrow no-break space U+202F (in the fonts) | same (`"fr"`) |
| Vietnamese | every syllable is a word, so a line can break at any space; a number stays with its noun or currency (3 hành động, 100.000 ₫); text must be NFC | `"vi"`: numbers + NFC |
| German | long compound words: no automatic hyphenation; leave room in boxes or put soft hyphens (U+00AD) into very long words (TextMesh Pro shows them only where it breaks) | text/UI design |
| Spanish | ¿ ¡ at the start of questions/exclamations (in the fonts) | translation |
| Japanese, Chinese | no spaces; closing punctuation, small kana and ー must not start a line, opening brackets must not end one | TextMesh Pro: the two LineBreaking files; legacy Text: see section 2 |
| Korean | wraps at spaces like English; a number stays with its counter (1장, 3회) as written, no space; NFC composes any separately typed jamo | TextMesh Pro: Use Modern Line Breaking; legacy Text: as is; `"ko"`: NFC and the number rule |
| English | nothing special | — |

Words joined by U+00A0 stay on one line in both the legacy Text and TextMesh Pro. TextMesh Pro also
keeps U+202F, U+2011 (no-break hyphen) and anything inside `<nobr>…</nobr>`. Check one string once in
your Unity version.

## 5. Things in narrative text that fonts cannot fix

* **Plural forms.** "Cost: 3 actions" with a variable number needs 3 forms in Czech, Polish,
  Russian and Ukrainian (cs: 1 akce, 2–4 akce, 5 akcí; pl: 1 akcja, 2–4 akcje, 5 akcji;
  ru: 1 действие, 2–4 действия, 5 действий, 21 действие). Vietnamese has one form (3 hành động).
  Use the plural support of your localisation system (Unity Localization: Smart Strings plural
  formatter) instead of "{0} actions" in one form.
* **Gender and case.** Names inserted into sentences change form in Czech/Polish/Russian
  ("Chráněn/Chráněna"). Write strings so inserted names stand alone, or give translators variants.
* **Length.** Czech, Polish, Russian, German, French and Vietnamese run 20–35% longer than English;
  Vietnamese is also taller (stacked marks). Japanese and Chinese are much shorter but taller glyphs.
  Plan text boxes or Best Fit / Auto Size for that.
* **Numbers.** Decimal comma (1,5) in cs/pl/ru/uk/fr/de/vi; thousands with a (no-break) space
  (1 000) in cs/pl/ru/uk/fr, with a dot in Vietnamese and German (100.000 ₫). Format numbers with the
  player's culture, not by hand.
* **Quotation marks.** Czech „…“, Polish „…”, Russian/Ukrainian «…», French « … », German „…“,
  Vietnamese “…”, Japanese 「…」, Chinese “…” or 「…」 (Traditional). All are in the fonts.
