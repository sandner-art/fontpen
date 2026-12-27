# fontpen — skeleton + pen font engine

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25698498.svg)](https://doi.org/10.5281/zenodo.25698498)

by **sandner-art** (Daniel Sandner, [ORCID 0000-0002-1041-814X](https://orcid.org/0000-0002-1041-814X)) · version 0.8.0 (see `CHANGELOG.md`) · https://github.com/sandner-art/fontpen

Glyphs are written as **centerline skeletons** plus a **pen**. The engine sweeps
the pen along each skeleton and produces clean, valid outlines, then builds
real font files with fontmake. The format is designed so that an LLM (or a
person) edits *structure and a few numbers* instead of drawing Bézier curves.

The included design, *Squarish Sans Proto*, is a Cyrillic companion in the style
of Gemunu Libre: same proportions, weights 200–800, metrics compatible, so it
works as Gemunu's fallback font for Cyrillic text.

It is also the toolchain behind the game fonts *Gemunu Libre Game*, *Dosis Game*
and *Gemunu Game JP / SC / TC / KR*: extending existing OFL fonts with Cyrillic and
Vietnamese drawn in their style, kerning for Unity (legacy `kern` table + GPOS),
spacing that works without kerning (Unity's legacy UI Text), CJK companions,
and the checks behind them. `tools/rebuild_all.sh` rebuilds all of them from the
Google Fonts sources (they are downloaded into `sources/`, output goes to `out/`).

```
pip install -e .            # or: pip install fonttools skia-pathops uharfbuzz freetype-py fontmake ufoLib2 numpy scipy scikit-image pillow opentype-sanitizer
sh tools/rebuild_all.sh     # ~25 min on 2 cores; STEPS="latin" or "cjk" for a part
```

`data/` holds measured parameters the tools read (`cjk_weight_map.json`: Gemunu
weight → source font weight axis; `dosis_fit/`: Dosis and Gemunu measurements for
`make_dosis_cyrillic.py`).

## What's in it

| | |
|---|---|
| Cyrillic | 76 letters: Russian (33+33), Ukrainian Є є І і Ї ї Ґ ґ, Belarusian Ў ў |
| Latin | 33 letters (A B C D E F H I K L M O P T U X a b c d e h i l m n o p q u x y) |
| Style match vs Gemunu (Latin, ink overlap) | 96–98% at ExtraLight, Regular, ExtraBold |
| Weights | 7 static TTFs (200–800) + variable TTF (`wght` 200–800) |
| Kerning | automatic, class-based: 74 / 68 classes, 532–1037 pairs per weight |
| Kerning formats | GPOS (browsers, HarfBuzz, Godot…) **and** legacy `kern` table (FreeType → Unity TextMeshPro) |
| Validation | all files pass OpenType Sanitizer; GPOS and `kern` values verified identical via HarfBuzz and FreeType |

No outline from Gemunu is used. Its proportions, spacing, stroke weights and
kerning *values* were measured and used as calibration targets; every outline
is generated from the skeletons.

## Using it in Unity (TextMeshPro)

1. Import `fonts/static/SquarishSansProto-<Weight>.ttf` (one per weight you use).
2. Font Asset Creator: Character Set → *Unicode Range (Hex)* `400-45F,490-491`,
   and enable **Get Kerning Pairs**. TextMeshPro reads kerning through FreeType,
   which only sees the legacy `kern` table — that's why the fonts carry one.
3. In your Gemunu font asset, add this asset to the **Fallback Font Assets** list.
   Latin, digits and punctuation keep coming from Gemunu; Cyrillic comes from here.

Note: Gemunu Libre stores its kerning only in GPOS, so TextMeshPro most likely
imports *no* kerning for it. `fontpen.kerning.flatten` + `tools/build.py`'s
`add_legacy_kern` can add a `kern` table to any font (OFL allows modifying
Gemunu; rename the modified copy).

## Layout

```
fontpen/geometry.py    pen sweep, corners, fills (the engine)
fontpen/dsl.py         .fpn design-file parser and evaluator
fontpen/outline.py     raw (overlapping) vs merged (overlaps removed, cuts applied)
fontpen/kerning.py     side profiles, auto-kerning, kerning classes
designs/squarish_sans.fpn       Latin, masters, pens, joints, spacing classes
designs/squarish_cyrillic.fpn   Cyrillic (includes the Latin file)
designs/variant_*.fpn           style variants made of a few override lines
designs/kana.fpn                Gemunu-style kana: pen K + hand overrides
designs/kana_traced.fpn         kana centerlines traced from M PLUS 1 (generated)
tools/build.py         static TTFs (each weight generated) + variable TTF + kerning
tools/proof.py         overlay against a reference font + overlap score
tools/preview.py       text preview straight from .fpn (`--kern` applies kerning)
tools/debug_glyph.py   one glyph: strokes, skeleton points, cuts
tools/kern_calibrate.py  fit kerner parameters to a reference font's own kerning
tools/fit_metrics.py   fit spacing formulas from a reference font
tools/specimen_cyr.py  specimens from built TTFs, shaped with HarfBuzz
tools/trace_skeleton.py  trace a font's strokes to centerlines -> .fpn (kana)
tools/build_cjk.py     CJK fallback fonts: weight/size matched, kana replaced, gaps filled
tools/tmp_charset.py   TextMeshPro character lists from localisation files
tools/fallback_render.py  render text the way TMP's fallback chain picks fonts
tools/game_kern.py     add a legacy kern table + accent fixes to an existing font
tools/sheet_export.py  printable drawing sheets: blank, trace-over (ghost), proof of a font
tools/sheet_import.py  scans / photos / generated images of sheets -> .fpn design
fontpen/sheet.py       sheet layout, corner markers, page code, photo rectification
fontpen/skeleton.py    centerline tracing shared by trace_skeleton and sheet_import
tests/fake_drawing.py  makes a realistic hand-drawn sheet + phone photo for testing
tools/merge_cyrillic.py  merge a Cyrillic companion into a Latin font (one file per weight)
tools/measure_family.py  measure a reference family: metrics, stems, widths fitted per weight
tools/make_dosis_cyrillic.py  writes designs/dosis_cyrillic.fpn from those measurements
tools/game_specimen.py  localised text set like TextMeshPro (fallback chain, kinsoku, kerning)
tools/add_vietnamese.py  add all 134 Vietnamese letters to an existing font: hook above, horn and
                       dot below drawn with the pen engine in the font's own style, stacked marks,
                       kerning, combining marks, ₫ (Gemunu Libre Game)
tools/vn_shapes.py     outline helpers: TrueType contours, pathops union, embolden_xy (shrink a
                       mark, keep its stroke weight), distance fields for mark spacing
tools/legacy_space.py  spacing that works without kerning (Unity legacy UI Text): widen only
                       letters whose marks would touch a real neighbour; hmtx/USE_MY_METRICS sync
tools/kern_add_lang.py  copy the designer's GPOS kerning for one more language into the kern table
tools/dosis_vietnamese.py  Dosis Game: Vietnamese kern table, ₫, narrower ĩ tilde, spacing
tools/vn_check.py      coverage, OTS, height of stacked capitals, collisions with kerning off
tools/legacy_specimen.py, tools/vn_specimen.py  specimen drawn like the legacy UI Text (FreeType)
tools/vn_zoom.py       big proof of a few strings with the ascender/baseline lines
tools/fix_style_names.py  bold flags + one family per weight (how Unity/FreeType sees the files)
tools/set_credits.py   original copyright/trademark notices kept, modifications credited
tools/cjk_legacy_specimen.py  ja / zh / ko as the legacy UI Text draws them (font switch + fallback)
tools/rebuild_all.sh   every game font from the Google Fonts sources, with checks
designs/dosis_cyrillic.fpn  the same skeletons re-proportioned and re-penned for Dosis
fonts/                 built fonts;  sources/  UFO masters + designspace
```

## Quick start

```bash
pip install fonttools skia-pathops ufoLib2 fontmake freetype-py pillow numpy uharfbuzz
python tools/preview.py out.png "Привет мир" --kern designs/squarish_cyrillic.fpn@400
python tools/build.py designs/squarish_cyrillic.fpn build --family "My Font"
```

## The design language (.fpn)

```
param  cap=635 xh=490 asc=675 desc=-190
master Regular wght=400 sv=81 sh=71 os=7          # one line per weight
derive SBs=80-0.099*sv                            # values that follow from weight
pen    o wx=sv*0.975 wy=sh*0.93 rx=67+0.72*wx ry=63+0.72*wy ri=2.5+0.075*sv k=0.70

glyph Pe-cy U+041F w=369+0.785*sv lsb=SBs rsb=SBs
  stroke S  wx/2,0  wx/2,cap-wy/2:s  W-wx/2,cap-wy/2:s  W-wx/2,0

glyph Iishort-cy U+0419 base=Ii-cy                # Й = И + breve
  use breve cx=W/2 by=cbrv
```

* **pen**: `wx` vertical-stroke thickness, `wy` horizontal (contrast), `rx/ry`
  outer corner radius, `ri` inner radius, `k` squareness (0.552 circle, 0.70 here).
* **stroke / closed / fill**: centerline points or a filled polygon; `x,y` are
  expressions. Modifiers: `:s` sharp, `:c` round fill corner, `:rx1.3` radius
  scale, `:rx=EXPR` absolute radius, `:ri=EXPR` inner radius, `:t=EXPR` local width.
* **cut**: polygon removed from the ink (static fonts only).
* **part / use**: reusable blocks; a pen can be passed as a parameter, so one
  part draws a capital and its small-cap lowercase.
* **base=**: start from another glyph (twins like А = A become components;
  Ё = Е + `use dier`).
* **include**: start from another design; later lines override.
* `stroke@static` / `stroke@vf`: line used in one build mode only.
* `metrics GLYPH w=.. lsb=.. rsb=..`: new metrics for a glyph defined earlier (a family
  variant re-proportions letters without repeating their skeletons).
* Pen extras: `rt=` rounded corners on flat stroke ends; `rxw= ryw= riw=` corner radii as
  a fraction of each stroke's own width (0.5 = semicircular bowls); stroke option
  `cap0=r cap1=r` for round ends.
* Heights inside letters are written as `322*cy` / `246*xy` (cy = cap/635, xy = xh/490),
  so a family with other cap and x-heights only changes `param cap= xh=`.

## Another family from the same skeletons (Dosis Cyrillic)

1. `measure_family.py` measures the reference at 3+ weights: cap/x-height, stems and bars,
   and every Latin letter's width and side bearings as a + b*sv.
2. `make_dosis_cyrillic.py` writes the variant: params, masters, pens (rounded ends, round
   bowls), spacing classes, Latin metrics, Cyrillic widths scaled like a similar Latin
   letter, plus a few shape overrides where the family differs (К-type arms, У, Л).
3. `proof.py` against the reference's Latin; `build.py`; `merge_cyrillic.py` into the
   reference font (look-alike letters stay the designer's own, kerning by side shape).

## Kerning model

For every row of a glyph side the engine measures the distance from ink to
edge. The designer's spacing is trusted, so kerning only comes from:

* **zone change** — a capital's side seen at x-height next to lowercase
  (T, Г, Р: the bar or bowl is out of reach, the side looks open);
* **facing openness** — rows where both sides are open at once (L+T, Т+А, Г+д).

Concavities with an abrupt edge (the counter of с, the arms of Е and З) count as
filled; V-shaped diagonals stay open. A collision check covers the full glyph
height including accents and descenders, and a soft ceiling limits extreme pairs.

Parameters were fitted to Gemunu Libre's own hand kerning (32 Latin letters ×
3 weights, extracted with HarfBuzz): correlation 0.51, with key pairs close —
LT −62/−70, TA −34/−37, AT −30/−30, To −30/−30, Ta −36/−30. It under-kerns FA
and PA and does not reproduce Gemunu's idiosyncratic X pairs (BX −38).

## Kana by tracing

`trace_skeleton.py` renders each kana of a source font, thins it to a skeleton,
prunes spurs, merges junctions, simplifies (RDP), snaps near-horizontal and
near-vertical runs and squares chamfered corners, then writes strokes for pen K.
The redrawn kana take Gemunu's stroke weight, corners and squareness; a few
glyphs need hand overrides (`designs/kana.fpn`). Treat the result as a draft for
native-reader review.

```bash
python tools/trace_skeleton.py "MPLUS1[wght].ttf" designs/kana_traced.fpn --wght 200 --chars "$(cat designs/kana_chars.txt)"
python tools/build_cjk.py JP "MPLUS1[wght].ttf" out/jp --family "Gemunu Game JP" --axis-key mplus1_wght \
       --kana designs/kana.fpn --fill "NotoSansJP[wght].ttf" --fill-axis-key noto_wght
```

## Drawing sheets (hand-drawn or generated letters -> font)

```bash
# 1. print a template (A4, 36 cells per page; --cols 4 for bigger cells)
python tools/sheet_export.py sheets/latin --preset latin,digits,punct
#    or trace-over letters of an existing font in light grey
python tools/sheet_export.py sheets/cyr --preset cyrillic --font MyFont.ttf --mode ghost
# 2. draw with a black pen/marker, scan or photograph the pages (any order, any rotation)
# 3. import, then build
python tools/sheet_import.py sheets/latin.json my.fpn photo1.jpg photo2.jpg scan.pdf \
       --style round --check check.png
python tools/build.py my.fpn build --family "My Font"
```

* The four ring markers fix perspective and rotation (the dotted one is top-left);
  a 12-bit code identifies each page, so photos can come in any order.
* Guide lines are printed in light blue and ignored when reading; so is the grey of
  ghost sheets. Shadows and uneven light are normalised away.
* Each letter becomes a skeleton; the measured stroke width becomes the weight
  you drew (`--weight`, default Regular), and ExtraLight..ExtraBold are generated.
* `--style round|squarish|square` picks the pen; the pen is one line in the output
  file, so the same drawing can be restyled later. `--corners square` squares off
  chamfers for geometric drawings; the default keeps curves as drawn.
* Stroke ends snap to the baseline, x-height, cap height, ascender and descender;
  bars snap to sit on or hang from them. Dots become dots, crossings get joints.
* `--include design.fpn --pen S` adds the drawn letters to an existing design
  (e.g. draw the missing Serbian letters for Squarish Sans in its own pen).
* `--check` writes an overlay per glyph: dark = both, red = drawn only, blue = redrawn.
* Image generators: give the model a blank template page and ask it to fill the
  cells; keep the corner marks. Then import as usual.
* Proof sheets: `sheet_export.py OUT --from-font --font X.ttf` prints every glyph
  with advance-width lines; `--preset eu,cyrillic --font X.ttf` crosses out the
  characters the font lacks (a printable coverage check).

Tested on a simulated hand-drawn sheet (tests/fake_drawing.py: wobbly marker
strokes, phone photo with perspective, shadow, blur, JPEG, one page upside down):
all pages identified, 78 glyphs imported, static + variable fonts built. A
round-trip of a finished font's proof sheet gives 90% ink overlap (the rest is
pen-corner style and the M's filled corner block).

## Known limits / next steps

* Missing for full Cyrillic localisation: № (U+2116, absent in Gemunu too);
  Serbian/Macedonian letters (Ђ Ј Љ Њ Ћ Џ Ѕ Ќ Ѓ) and Bulgarian/Serbian
  alternate forms.
* Latin is partial and there are no digits or punctuation — fine as Gemunu's
  fallback, not yet a standalone font.
* Kerning is automatic and should get a visual review pass on real UI strings.
* Even-stroke styles fit the pen model best; high contrast and serifs need
  pen angle, varying width and serif parts.
* Vietnamese marks are generated per font from measurements of its own marks;
  the horn has two alternative styles (`--horn low`, `--horn flick`) for other
  designs. Stacked capitals in heavy weights go above the ascender rather than
  being squashed (the penalty is a parameter of `Builder`).
* Next: MCP server exposing preview / proof / build / kern as tools; importers
  for KanjiVG / Make Me a Hanzi / Hangul jamo skeletons.

## Citing and archiving

`CITATION.cff` (GitHub's "Cite this repository") and `.zenodo.json` hold the metadata.
To archive every release on Zenodo with a DOI: sign in at zenodo.org with GitHub,
open *Settings → GitHub*, switch on `sandner-art/fontpen`, then publish a GitHub
release (tag `v0.8.0`, …). Zenodo archives the release and mints a DOI (one per
version plus a concept DOI for all versions) for the README badge.

To cite fontpen (all versions): Sandner, D. *fontpen: skeleton + pen font engine and
game-font toolchain*. Zenodo. https://doi.org/10.5281/zenodo.25698498. The DOI of
each single version is on its Zenodo page.

## Licence

The fontpen code is licensed under the **Apache License 2.0** (`LICENSE`), copyright
2026 sandner-art. `NOTICE` lists the few files that stay under the SIL Open Font
License 1.1 because they are derived from OFL fonts (the traced kana, proof sheets
of Gemunu Libre Game).

Fonts built with fontpen from OFL fonts stay under the SIL Open Font License 1.1:
`tools/set_credits.py` keeps the original copyright notices and credits the
modifications.

