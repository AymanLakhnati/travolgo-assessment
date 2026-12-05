# Report assets

## Fonts: STIX Two Text (SIL Open Font License 1.1)

Used by `scripts/build_report.py` and embedded (subsetted) in `report/report.pdf`,
so the build needs no system fonts and no network.

- Upstream: <https://github.com/stipub/stixfonts>
- Tag `v2.13b171`, commit `744a22a4dd626cd14d75728aef34fc8ad7c85db0`
- Files copied unchanged from `fonts/static_ttf/` and `OFL.txt` at that commit.
  Each download was checked against the git blob hash in the upstream tree.
- Licence and copyright notice: [`fonts/OFL.txt`](fonts/OFL.txt)

| file | SHA-256 |
|---|---|
| `STIXTwoText-Regular.ttf` | `0566a1be411c0b2463fad8563b33f1c299442b8882c7fce9ef95e079f43233da` |
| `STIXTwoText-Italic.ttf` | `5a0ed1c0c1d3d4f83f2d00bcd4a0a991a7b0755beacee0a57b26762327a84c22` |
| `STIXTwoText-Bold.ttf` | `89adbb9907c40465e061f084598dbebd5a802e30c6e2d38612205b9c87281cae` |
| `STIXTwoText-BoldItalic.ttf` | `f11eced04bcd8919ad92ccc0251878be9a46fa45fa76c514e3abfbf605a3160f` |
| `OFL.txt` | `0c8825913b60d858aacdb33c4ca6660a7d64b0d6464702efbb19313f5765861a` |

These faces have no glyphs for the approximately-equal, arrow, less-or-equal and
greater-or-equal signs; the report text avoids them.
