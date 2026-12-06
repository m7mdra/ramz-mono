# Ramz Mono

A developer font for Arabic and code, for editors, IDEs and terminals. Latin and code ligatures
come from Fira Code; Arabic comes from Cascadia Code, reworked so every character keeps its own
column and its marks sit where Arabic expects them.

One build serves every app. One character per column keeps code aligned in an editor and keeps
letters joined in a terminal, where each character gets its own cell.

| In a terminal | |
|---|---|
| Ramz Mono | ![Ramz Mono in a terminal](docs/terminal-ramz-mono.png) |
| Cascadia Code | ![Cascadia Code in a terminal](docs/terminal-cascadia-code.png) |

## What it is

- **Version:** 1.000.
- **Latin, code ligatures, metrics:** Fira Code 6.2. Same column width, same line height, same
  shaping; only the fixes listed below.
- **Arabic:** Cascadia Code 2407.24: 303 characters from the Arabic blocks, with their joining
  and mark positioning, plus the inverted damma (ٗ) Urdu uses.
- **Joiners:** zero-width glyphs for ZWNJ, ZWJ, LRM and RLM, which neither font has.
- **Punctuation:** ‐ ′ ″ from Cascadia, which Arabic-script orthographies list and Fira lacks.
- **Size:** Arabic keeps the height Cascadia gives it next to its Latin. Both fonts use a
  1200-unit column, so widths are untouched and joins meet at the column edges.
- **Weights:** Light, Regular, Retina, Medium, SemiBold and Bold.
- **Names:** Ramz Mono, رمز مونو in Arabic menus.

## How it differs from Cascadia's Arabic

Cascadia sometimes fits more than one letter into a column. In an editor that throws column
counts off; in a terminal it leaves an empty cell and a gap. Ramz Mono changes these, and only
these:

| Pattern | Example | Cascadia | Ramz Mono |
|---|---|---|---|
| Lam-alef | لا، سلام | one column, the alef half zero-width | the same shape, centred across its two columns |
| Short alef after an initial letter | با، تا | squeezed into one column | ordinary joined forms |
| Allah | الله، بالله، لله | the ﷲ glyph in two columns | four columns, shadda and superscript alef added |
| Vowels on uncovered letters | ذَ، ذٰلك | left in a default place, colliding with tall or dotted letters | attached above or below the letter |
| Vowels on the alef of lam-alef | لاَ، كلاّ | stacked on the alef half | attached above its stroke |
| Vowels on a dotted circle | ◌َ | attached only inside an Arabic run | attached anywhere |
| High hamza | ٴ | a copy of the hamza-above mark | a spacing letter: hamza, raised |

### Allah

Shadda and superscript alef are added over the second lam of a lam lam heh whose first lam starts
a joined group (الله، والله، بالله، عبدالله، لله، الحمد لله) and of فلله. They are not added
when the heh is not final (اللهم، اللهو), when the word already has marks (اللّٰه), or when a
zero-width joiner sits inside it.

[Unicode Technical Note #46](https://www.unicode.org/notes/tn46/) asks for less: only after an
isolated alef, or with a typed shadda, because the same letters spell other words in Persian
(لله, "tutor"). Ramz Mono follows Arabic usage instead.

## Fixes to its sources

FontBakery flags these in Fira Code or Cascadia Code; Ramz Mono fixes them (`fixes.py`):

- PANOSE says monospaced; the hinting flag for integer sizes is set.
- Nested and transformed components flattened; outlines with a repeated segment cleaned.
- The invalid script tags `zinh` and `zyyy` removed; feature tags sorted.
- U+0335 and U+0336 drawn as zero-width overlays, as Unicode defines them; the soft hyphen unmapped.
- Stylistic sets named, from Fira Code's own feature sources.
- Unreachable glyphs pruned; glyph names kept to 31 characters.

## Quality checks

`qa.py` runs the tools Arabic fonts are tested with and writes `dist/qa/report.html`:

| Tool | What it checks |
|---|---|
| `check.py` | this repo's checks: Arabic against Cascadia, Latin against Fira, columns, lam-alef, Allah, vowels, metrics, the fixes |
| [FontBakery](https://font-bakery.readthedocs.io/) | the universal profile, also run on Fira Code and Cascadia Code so each finding says where it came from |
| [Shaperglot](https://shaperglot.readthedocs.io/) | Arabic, Persian and Urdu support, by shaping |
| [Hyperglot](https://github.com/rosettatype/hyperglot) | orthographies, marks, joining and mark attachment |
| Core Text | Apple's text engine (Xcode, Safari, TextEdit) shapes every test string as HarfBuzz does |

A finding that cannot be fixed without harming the font is accepted in `data/qa-accepted.json`,
with its reason and the condition it holds under. The report is green when nothing else is open.

```bash
python3 -m venv .venv-qa
.venv-qa/bin/pip install -r requirements-qa.txt
cargo install shaperglot-cli --root .venv-qa      # Shaperglot's Python wheel does not load on recent macOS
.venv/bin/python qa.py --weight all               # needs swiftc for the Core Text tool
```

## Install

Copy `dist/RamzMono-*.ttf` into `~/Library/Fonts` (macOS), then pick **Ramz Mono** in the app.
Apps read the font list when they start, so restart the app after installing.

Terminals lay out right-to-left text themselves, and most need it turned on: set the font to
Ramz Mono and enable right-to-left text in the terminal's settings, if it offers it.

## Build

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python build.py                 # dist/RamzMono-*.ttf
.venv/bin/python check.py                 # compares the build with both sources
.venv/bin/python playground.py            # dist/playground.html
```

`build.py` downloads both releases into `cache/` and checks them against pinned SHA-256 sums.

`--arabic-size 0.81` shrinks Arabic until its common letters stay inside the line; check such a
build with the same flag. At the default size, a few descenders (final ي، م، ج) reach about 1 px
below it. Everything builds into `dist/`, which git ignores.

`check.py` shapes Arabic and code samples with HarfBuzz and checks, for every weight:

- Arabic shapes as Cascadia does, apart from the changes above, with marks at the scaled heights.
- Fira Code's own text shapes exactly as before.
- Every letter takes one column; lam-alef spans its two; the Allah cases add marks exactly where
  listed; every vowel attaches to every letter form, alone, initial, medial and final.
- Line metrics, widths, names, coverage and the zero-width joiners.

The Arabic samples live in `data/samples.json` and the Arabic family name in `data/names.json`.

`playground.py` writes one offline page with the fonts embedded: type any text, and compare the
font with the installed Cascadia Code and Fira Code at any size and weight.

## Limits

- The Arabic is Cascadia's design, not Fira's. Fira Code has none of its own.
- A standalone lam-alef sits centred on its two columns, with a little space each side.
- Missing, as in Cascadia: the word ligatures ﷺ ﷻ ﷼ ﷽ (only ﷲ is there), the Saudi Riyal sign
  U+20C1, the per-ten-thousand sign U+060A, and 20 of the 24 Quranic annotation marks.
- Windows apps that draw text with GDI clip what lies outside the Windows line box, which Ramz Mono
  keeps at Fira Code's 1800 above and 600 below: vowels over tall letters or under deep ones, and
  Fira's box-drawing overshoot. Covering them would make those apps' lines about 50% taller.
  Apps on DirectWrite or their own rendering (VS Code, JetBrains IDEs, Windows Terminal, browsers),
  and macOS and Linux, are not affected.
- Core Text splits alef madda before a vowel (آً) into alef and madda; HarfBuzz keeps it whole.
  Alef madda does not take a vowel in Arabic spelling.
- ﷲ is one character, so it gets one column; its glyph spills into the next.
- Right-to-left layout is the app's job, and in terminals it is often partial: columns of
  right-to-left text separated by spaces can swap.

## License

The fonts are under the SIL Open Font License 1.1, in [OFL.txt](OFL.txt), with both copyright
notices. Cascadia Code is a Reserved Font Name, so a build may not use it in its name. Ramz Mono
acknowledges Fira Code and Cascadia Code; neither project endorses it.
