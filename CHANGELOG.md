# Changelog

fontpen by sandner-art. Versions before 0.8.0 are reconstructed from the development
history; the game fonts built with each version are noted.

## 0.8.0 — 2026-12-27

* `tools/fix_style_names.py`: Bold files carry the bold flags (OS/2 fsSelection,
  head.macStyle); every weight is one family for FreeType/Unity (name IDs 16/17
  removed, "Family Light", "Family ExtraBold"…; Regular + Bold style-linked).
  Applied by `build_cjk.py` and to all game fonts.
* `tools/set_credits.py`: original copyright and trademark notices kept word for
  word (the family rename in `game_kern.py` had rewritten them; fixed there too),
  modifications credited to sandner-art, vendor ID NONE.
* `tools/rebuild_all.sh`: every delivered font from the Google Fonts sources in one run.
* Gemunu Game SC/TC rebuilt; Korean in `loc_typography` (NFC, number rule);
  `cjk_legacy_specimen.py`.
* Parameter files moved from `out/` to `data/` (`cjk_weight_map.json`, `dosis_fit/`).
* `pyproject.toml` (author, dependencies), `.gitignore`, this changelog.
* Licence: Apache 2.0 for the code (`LICENSE`, `NOTICE`), OFL 1.1 kept for the
  files derived from OFL fonts; `CITATION.cff` and `.zenodo.json` for Zenodo.

## 0.7.0 — 2026-12-15

* Vietnamese: `add_vietnamese.py` (hook above, horn and dot below drawn with the pen
  engine in the font's style, stacked marks the Vietnamese way, ĩ narrow tilde, ỵ),
  `vn_shapes.py` (`embolden_xy`, distance fields), `dosis_vietnamese.py`,
  `kern_add_lang.py`, `vn_check.py`, `vn_zoom.py`.
* Unity legacy UI Text: `legacy_space.py` (spacing that works without kerning,
  USE_MY_METRICS sync), `legacy_specimen.py` / `vn_specimen.py` (FreeType rendering
  without kerning), `LegacyFontSwitcher.cs` / `LegacyFontRole.cs`, NFC in
  `loc_typography` / `LocTypography.cs`.

## 0.6.0

* Unity localisation: `loc_typography.py` and `LocTypography.cs` (no-break spaces
  for cs, sk, pl, ru, uk, be, fr), `CjkFallbackSwitcher.cs`, TextMesh Pro
  line-breaking files, `README-UNITY.md`.

## 0.5.0

* One file per weight: `merge_cyrillic.py` (look-alike letters mapped to the base
  font's own glyphs, the rest copied from the companion, kerning by side-shape
  analogy with a collision guard).
* Dosis-style Cyrillic: `measure_family.py`, `make_dosis_cyrillic.py`,
  `designs/dosis_cyrillic.fpn`; pen attributes `rt` and `rxw/ryw/riw`.
* `game_specimen.py`.

## 0.4.0

* Drawing sheets: `sheet_export.py` / `sheet_import.py` (templates, photos and
  scans to `.fpn`), proof sheets; design variants (Д wide / narrow, rounded,
  techno); Gemunu-style M and N fixes.

## 0.3.0

* CJK companions: `build_cjk.py` (JP from M PLUS 1 with Noto Sans JP filling the
  gaps, SC / TC / KR from Noto Sans), weights matched to Gemunu by stem
  measurement; kana redrawn with fontpen from traced centerlines
  (`trace_skeleton.py`, `designs/kana.fpn`); `tmp_charset.py`.

## 0.2.0

* `game_kern.py`: game statics from variable fonts, the designer's GPOS kerning
  written to a legacy `kern` table, accent-collision fixes for
  en, cs, sk, pl, es, fr, de, it, pt, ro, hu, nl; `compare_kern.py`.

## 0.1.0

* Skeleton + pen engine (`fontpen/geometry.py`, `outline.py`), the `.fpn` design
  language (`dsl.py`), automatic class kerning with GPOS + `kern` output
  (`kerning.py`), static and variable builds with fontmake (`tools/build.py`).
* Squarish Sans Proto: a Gemunu-style Cyrillic companion, 7 weights.
