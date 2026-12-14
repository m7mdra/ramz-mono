# Ramz Mono

A developer font for Arabic and code, for editors, IDEs and terminals: Fira Code's Latin and code
ligatures with Cascadia Code's Arabic, reworked so every character keeps its own column.

| In a terminal | |
|---|---|
| Ramz Mono | ![Ramz Mono in a terminal](images/terminal-ramz-mono.png) |
| Cascadia Code | ![Cascadia Code in a terminal](images/terminal-cascadia-code.png) |

## What it is

- Version 1.101, in six weights: Light, Regular, Retina, Medium, SemiBold and Bold.
- Latin, code ligatures and metrics from Fira Code 6.2.
- Arabic, Persian and Urdu from Cascadia Code 2407.24.
- The Saudi Riyal sign (U+20C1) in every weight, drawn from the Saudi Central Bank's reference design and
  [guidelines for font designers](https://www.sama.gov.sa/en-US/Currency/SRS/Pages/Guideline.aspx).
- Named رمز مونو in Arabic menus.

## How it differs from Cascadia's Arabic

| Pattern | Example | Cascadia | Ramz Mono |
|---|---|---|---|
| Lam-alef | لا، سلام | squeezed into one column | the same shape across its two columns |
| Short alef after an initial letter | با، تا | squeezed into one column | ordinary joined forms |
| Allah | الله، بالله، لله | the ﷲ glyph in two columns | four columns, shadda and superscript alef added |
| The Allah sign | ﷲ | runs into the next column | squeezed into its own column |
| Vowels | ذَ، ذٰلك، لاَ | some collide with dots or float loose | attached clear of every letter |
| High hamza | ٴ | a copy of the hamza-above mark | a spacing letter |

The Allah marks follow Arabic usage, a little wider than
[Unicode Technical Note #46](https://www.unicode.org/notes/tn46/): not in اللهم or اللهو, and
never where a mark or a zero-width joiner is typed inside the word.

## Install

Download the zip from the [latest release](https://github.com/m7mdra/ramz-mono/releases/latest), or take `fonts/` from
this repo, then restart the app. In a terminal, turn on right-to-left text if it offers it.

## Build

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python build.py      # dist/RamzMono-*.ttf
.venv/bin/python check.py      # tests every weight
.venv/bin/python site.py       # refreshes docs/ and fonts/, writes dist/RamzMono-<version>.zip
```

The QA report runs FontBakery, Shaperglot, Hyperglot and Apple's Core Text; accepted findings and
their reasons are in `data/qa-accepted.json`.

```bash
python3 -m venv .venv-qa && .venv-qa/bin/pip install -r requirements-qa.txt
cargo install shaperglot-cli --root .venv-qa
.venv/bin/python qa.py --weight all    # dist/qa/report.html
```

## Release

Set `VERSION` and `RELEASE_DATE` in `build.py`, build, check, run the QA and `site.py`, and merge. Then tag the
merge and attach the zip; the overview page's download button finds the latest release through GitHub's API.

```bash
version=$(.venv/bin/python -c "import build; print(build.VERSION)")
gh release create "v$version" "dist/RamzMono-$version.zip" --target main --title "Ramz Mono $version" --notes-file notes.md
```

## Limits

- The Arabic letter shapes are Cascadia Code's: Ramz Mono changes their spacing, joins and marks, not how
  they are drawn.
- Missing: ﷺ ﷻ ﷼ ﷽, U+060A and most Quranic marks.
- In SemiBold and Bold the riyal sign is lighter than the text: its strokes stop thickening where the gaps
  between them, or its arms, would shrink too far.
- Windows apps that draw with GDI clip tall vowels: the Windows line box stays Fira Code's.
- Right-to-left layout is the app's job, and in terminals it is often partial.

## License

Ramz Mono is by Mohamed Elshiekh. SIL Open Font License 1.1, see [LICENSE](LICENSE). Built on Fira Code and
Cascadia Code (a Reserved Font Name); neither project endorses Ramz Mono.
