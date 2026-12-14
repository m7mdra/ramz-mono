#!/usr/bin/env python3
"""Check a Ramz Mono build against Fira Code and Cascadia Code."""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import unicodedata
from pathlib import Path

import pathops
import uharfbuzz as hb
from fontTools.pens.areaPen import AreaPen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

import build
import fixes
import riyal

SAMPLES = json.loads((build.ROOT / "data" / "samples.json").read_text(encoding="utf-8"))
ARABIC_SAMPLES = tuple(SAMPLES["arabic"])
# Whether the font adds shadda and superscript alef to lam lam heh (build.add_allah_marks).
ALLAH_CASES = tuple((text, wanted) for text, wanted in SAMPLES["allah"])
ALEF_MARKS = tuple(SAMPLES["alef_marks"])
CODE_SAMPLES = (
    "-> => != === !== <= >= <!-- --> |> <| :: ...",
    "www 0xFF 1/2 fi fl == != /* */ //",
    "fun main() { println(\"Hi\") }",
)


def shape(path: Path, text: str, features: dict[str, bool] | None = None) -> list[tuple[str, int, int, int, int]]:
    font = hb.Font(hb.Face(hb.Blob.from_file_path(str(path))))
    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.guess_segment_properties()
    hb.shape(font, buffer, features or {})
    return [
        (font.glyph_to_string(info.codepoint), pos.x_advance, pos.x_offset, pos.y_offset, info.cluster)
        for info, pos in zip(buffer.glyph_infos, buffer.glyph_positions)
    ]


def source_name(name: str, reference_names: set[str]) -> str:
    """The merger renames a glyph whose name Fira Code already uses: LIG becomes LIG.1."""
    base = re.sub(r"\.\d+$", "", name)
    return base if name not in reference_names and base in reference_names else name


def added_marks(glyphs: list, text: str) -> int:
    return sum(g[0] == build.SHADDA for g in glyphs) - text.count("\u0651")


def without_allah_marks(glyphs: list, text: str) -> list:
    """Drops the marks the build adds to an Allah; Cascadia has no such rule."""
    glyphs, extra = list(glyphs), added_marks(glyphs, text)
    i = 0
    while extra and i < len(glyphs) - 1:
        if (glyphs[i][0], glyphs[i + 1][0]) == (build.SUPERSCRIPT_ALEF, build.SHADDA):
            del glyphs[i : i + 2]
            extra -= 1
        else:
            i += 1
    return glyphs


def cells(char: str) -> int:
    return 0 if unicodedata.category(char) in ("Mn", "Me", "Cf") else 1


class Report:
    def __init__(self, label: str) -> None:
        self.label = label
        self.failures: list[str] = []

    def expect(self, ok: bool, message: str) -> None:
        if not ok:
            self.failures.append(message)


def check_arabic(report: Report, built: Path, reference: Path, factor: float) -> None:
    # The build shortens long glyph names, as fixes.short_name does here.
    reference_names = {fixes.short_name(n) for n in TTFont(reference).getGlyphOrder()}
    off = {tag: False for tag in build.DROPPED_FEATURES}
    for text in ARABIC_SAMPLES:
        got = shape(built, text)
        want = [(fixes.short_name(w[0]), *w[1:]) for w in shape(reference, text, off)]
        got = without_allah_marks([(source_name(g[0], reference_names), *g[1:]) for g in got], text)
        report.expect(all(g[0] != ".notdef" for g in got), f"missing glyphs in {text!r}")
        report.expect([g[0] for g in got] == [w[0] for w in want], f"Arabic glyphs differ from Cascadia in {text!r}")
        # The build moves lam-alef and attaches the marks Cascadia leaves loose, on purpose;
        # check_lam_alef and check_marks_attach cover those.
        moved = {g[4] for g in got if g[0].endswith(".rlig")}
        # A mark stacked on a loose one moves with it.
        loose = {w[4] for w in want if w[1] == 0 and w[2:4] == (0, 0)}
        kept = [(g, w) for g, w in zip(got, want) if g[4] not in moved and not (g[4] in loose and g[1] == 0)]
        report.expect(all(g[1:3] == w[1:3] for g, w in kept), f"Arabic positions differ from Cascadia in {text!r}")
        report.expect(
            all(abs(g[3] - round(w[3] * factor)) <= 1 for g, w in kept), f"mark heights differ in {text!r}"
        )


def check_cells(report: Report, built: Path, cell: int) -> None:
    """Every character takes the cells a terminal gives it: one per letter, none per mark."""
    for text in ARABIC_SAMPLES:
        glyphs = shape(built, text)
        starts = sorted({g[4] for g in glyphs}) + [len(text)]
        span = {start: text[start:end] for start, end in zip(starts, starts[1:])}
        width = {start: 0 for start in span}
        for g in glyphs:
            width[g[4]] += g[1]
        squeezed = [span[s] for s in span if width[s] != cell * sum(cells(c) for c in span[s])]
        report.expect(not squeezed, f"characters not one cell each in {text!r}: {squeezed}")


LAM_ALEF = tuple((text, joins) for text, joins in SAMPLES["lam_alef"])


def check_lam_alef(report: Report, built: Path, font: TTFont, cell: int) -> None:
    """Lam-alef spans its two cells: centred when alone, reaching the letter before when joined."""
    glyph_set = font.getGlyphSet()
    for text, joins in LAM_ALEF:
        x, ink, pair_start = 0, [], None
        for name, advance, x_offset, _, _ in shape(built, text):
            if name.endswith(".rlig"):
                pen = BoundsPen(glyph_set)
                glyph_set[name].draw(pen)
                ink += [x + x_offset + pen.bounds[0], x + x_offset + pen.bounds[2]]
                pair_start = x if pair_start is None else pair_start
            x += advance
        if pair_start is None:
            report.expect(False, f"no lam-alef in {text!r}")
            continue
        middle = pair_start + cell
        spans = min(ink) < middle - cell / 4 and max(ink) > middle + cell / 4
        report.expect(spans, f"lam-alef does not span both cells in {text!r}")
        if joins:
            report.expect(max(ink) >= pair_start + 2 * cell, f"lam-alef does not reach the letter before in {text!r}")
        else:
            report.expect(abs((min(ink) + max(ink)) / 2 - middle) <= cell / 6, f"lam-alef is off centre in {text!r}")


def check_allah(report: Report, built: Path) -> None:
    for text, wanted in ALLAH_CASES:
        glyphs = shape(built, text)
        report.expect(added_marks(glyphs, text) == int(wanted), f"Allah marks {'missing' if wanted else 'added'} in {text!r}")
        if wanted:
            superscript = sum(g[0] == build.SUPERSCRIPT_ALEF for g in glyphs) - text.count("\u0670")
            report.expect(superscript == 1, f"superscript alef missing in {text!r}")


def check_alef_marks(report: Report, built: Path, font: TTFont) -> None:
    """A vowel on the alef of lam-alef attaches above the alef's stroke."""
    glyph_set = font.getGlyphSet()

    def ink(name: str):
        pen = BoundsPen(glyph_set)
        glyph_set[name].draw(pen)
        return pen.bounds

    for text in ALEF_MARKS:
        glyphs = shape(built, text)
        alef = next(g for g in glyphs if g[0].endswith(".rlig") and not g[0].startswith("uni0644"))
        mark = next(g for g in glyphs if g[4] == alef[4] and g is not alef and g[1] == 0)
        top = ink(alef[0])[3]
        bottom = mark[3] + ink(mark[0])[1]
        report.expect(bottom >= top - 40, f"vowel overlaps the alef in {text!r}")


# Arabic letters, then Persian and Urdu ones.
LETTERS = [chr(u) for u in [*range(0x0621, 0x0640), *range(0x0641, 0x064B), 0x067E, 0x0686, 0x0698, 0x06AF, 0x06A9, 0x06CC, 0x06D2]]
MARKS = "\u064B\u064C\u064D\u064E\u064F\u0650\u0651\u0652\u0670"
# Alone, initial, medial and final, by tatweel on either side.
FORMS = ("{}{}", "{}{}\u0640", "\u0640{}{}\u0640", "\u0640{}{}")


class Ink:
    """Glyph outlines as paths, to measure how much two placed glyphs overlap."""

    def __init__(self, font: TTFont) -> None:
        self.glyph_set, self.paths = font.getGlyphSet(), {}

    def placed(self, name: str, dx: float, dy: float) -> pathops.Path:
        if name not in self.paths:
            recording, path = DecomposingRecordingPen(self.glyph_set), pathops.Path()
            self.glyph_set[name].draw(recording)
            recording.replay(path.getPen())
            self.paths[name] = path
        moved = pathops.Path()
        self.paths[name].draw(TransformPen(moved.getPen(), (1, 0, 0, 1, dx, dy)))
        return moved


def area(path: pathops.Path) -> float:
    pen = AreaPen()
    path.draw(pen)
    return abs(pen.value)


def placed_glyphs(built: Path, ink: Ink, text: str) -> list[tuple[str, bool, pathops.Path]]:
    """Each glyph's name, whether it is a zero-width mark, and its outline where the shaper put it."""
    x, out = 0, []
    for name, advance, x_offset, y_offset, _ in shape(built, text):
        out.append((name, advance == 0, ink.placed(name, x + x_offset, y_offset)))
        x += advance
    return out


def collisions(glyphs: list, limit: float = 0.02) -> list[str]:
    """Marks overlapping a letter, or another mark, by more than `limit` of their own area."""
    found = []
    for i, (name, is_mark, path) in enumerate(glyphs):
        own = area(path)
        if not is_mark or not own:
            continue
        for j, (other, other_mark, other_path) in enumerate(glyphs):
            if j == i or (other_mark and j < i) or not area(other_path):
                continue
            if area(pathops.op(path, other_path, pathops.PathOp.INTERSECTION)) > limit * min(own, area(other_path)):
                found.append(f"{name}/{other}")
    return found


def check_marks_attach(report: Report, built: Path, font: TTFont) -> None:
    """Every vowel attaches to every letter form, clear of the letter's outline."""
    cmap, ink = font.getBestCmap(), Ink(font)
    loose, hitting = [], []
    for mark in MARKS:
        for form in FORMS:
            for letter in LETTERS:
                text = form.format(letter, mark)
                placed = [g for g in shape(built, text) if g[0] == cmap[ord(mark)]]
                if placed and placed[0][2:4] == (0, 0):
                    loose.append(text)
                if collisions(placed_glyphs(built, ink, text)):
                    hitting.append(text)
    report.expect(not loose, f"{len(loose)} vowels left unattached, e.g. {loose[:6]}")
    report.expect(not hitting, f"{len(hitting)} vowels overlap their letter, e.g. {hitting[:6]}")


# Mark pairs that stack: shadda with each vowel, and madda over inverted damma.
STACKS = ("\u0651\u064E", "\u0651\u064F", "\u0651\u064B", "\u0651\u064C", "\u0651\u0670", "\u0651\u0657", "\u0657\u0653")
STACK_BASES = [chr(u) for u in (0x0628, 0x0646, 0x0645, 0x0644, 0x0643, 0x0647, 0x0633, 0x0639)]


def check_mark_stacking(report: Report, built: Path, font: TTFont) -> None:
    """Stacked marks clear each other and the letter."""
    ink = Ink(font)
    hitting = []
    for pair in STACKS:
        for form in FORMS:
            for letter in STACK_BASES:
                text = form.format(letter, pair)
                found = collisions(placed_glyphs(built, ink, text))
                if found:
                    hitting.append((text, found[0]))
    report.expect(not hitting, f"{len(hitting)} stacked marks collide, e.g. {hitting[:4]}")


def check_fixes(report: Report, built: Path, font: TTFont) -> None:
    """What FontBakery, Shaperglot, Hyperglot and Core Text asked for stays fixed."""
    cmap, hmtx = font.getBestCmap(), font["hmtx"]
    classes = font["GDEF"].table.GlyphClassDef.classDefs
    glyph_set = font.getGlyphSet()

    def area(name: str) -> float:
        pen = AreaPen(glyph_set)
        glyph_set[name].draw(pen)
        return abs(pen.value)

    high = cmap.get(build.HIGH_HAMZA)
    report.expect(high is not None and classes.get(high, 1) == 1, "high hamza is classed as a mark")
    report.expect(high is not None and 0.9 <= area(high) / area(cmap[build.HAMZA]) <= 1.1, "high hamza is not hamza-sized")
    inverted = cmap.get(build.INVERTED_DAMMA)
    report.expect(inverted is not None and hmtx[inverted][0] == 0 and classes.get(inverted) == 3, "inverted damma missing or spacing")
    missing = [f"U+{u:04X}" for u in build.PUNCTUATION if u not in cmap]
    report.expect(not missing, f"punctuation missing: {missing}")
    loose = []
    for mark in MARKS + "\u0657":
        placed = [g for g in shape(built, "\u25CC" + mark) if g[1] == 0]
        if not placed or placed[0][2:4] == (0, 0):
            loose.append(f"U+{ord(mark):04X}")
    report.expect(not loose, f"marks loose on a dotted circle: {loose}")
    overlays = [f"U+{u:04X}" for u in fixes.OVERLAYS if hmtx[cmap[u]][0] != 0 or classes.get(cmap[u]) != 3]
    report.expect(not overlays, f"combining overlays still spacing: {overlays}")
    # head stores the version in 16.16 fixed point, which cannot hold 1.100 exactly.
    report.expect(round(font["head"].fontRevision, 3) == float(build.VERSION), "head version is not the build's")
    report.expect(font["name"].getDebugName(5).startswith(f"Version {build.VERSION}"), "name version is not the build's")
    long_names = [n for n in font.getGlyphOrder() if len(n) > fixes.MAX_GLYPH_NAME]
    report.expect(not long_names, f"glyph names over {fixes.MAX_GLYPH_NAME} characters: {long_names[:4]}")
    scripts = {r.ScriptTag for t in ("GSUB", "GPOS") for r in font[t].table.ScriptList.ScriptRecord}
    report.expect(not scripts & fixes.INVALID_SCRIPTS, f"invalid script tags: {sorted(scripts & fixes.INVALID_SCRIPTS)}")


def check_signs(report: Report, built: Path, font: TTFont, cascadia: TTFont, cell: int) -> None:
    """The riyal sign and the Allah ligature each keep to one cell; the sign stands on the figures' line,
    and the squeezed ligature keeps its stems apart."""
    cmap, hmtx, glyph_set = font.getBestCmap(), font["hmtx"], font.getGlyphSet()
    classes = font["GDEF"].table.GlyphClassDef.classDefs

    def ink(name: str) -> tuple[float, float, float, float]:
        pen = BoundsPen(glyph_set)
        glyph_set[name].draw(pen)
        return pen.bounds

    for codepoint in (riyal.CODEPOINT, build.ALLAH_LIGATURE):
        label, name = f"U+{codepoint:04X}", cmap.get(codepoint)
        report.expect(name is not None, f"{label} is missing")
        if name is None:
            continue
        x_min, _, x_max, _ = ink(name)
        report.expect(hmtx[name][0] == cell and classes.get(name) in (1, 2), f"{label} is not a spacing glyph one cell wide")
        report.expect(0 <= x_min and x_max <= cell, f"{label} inks outside its cell: {x_min:.0f} to {x_max:.0f}")
        glyphs = shape(built, chr(codepoint))
        report.expect(len(glyphs) == 1 and glyphs[0][1] == cell, f"{label} does not shape to one cell")
    sign = cmap.get(riyal.CODEPOINT)
    if sign is not None:
        _, y_min, _, y_max = ink(sign)
        figures = ink(cmap[ord("7")])[3]
        report.expect(abs(y_max - figures) <= 1, f"riyal sign tops at {y_max:.0f}, the figures at {figures:.0f}")
        report.expect(y_min < 0, "the riyal sign's dots do not reach below the baseline")
    ligature = cmap.get(build.ALLAH_LIGATURE)
    if ligature is not None:
        squeezed = build.glyph_path(glyph_set, ligature)
        drawn = build.glyph_path(cascadia.getGlyphSet(), cascadia.getBestCmap()[build.ALLAH_LIGATURE])
        rows = [(len(build.slice_pieces(squeezed, s)), len(build.slice_pieces(drawn, s))) for s in build.STEM_ROWS]
        report.expect(all(a == b for a, b in rows), f"the Allah ligature's stems run together: {rows}")


def check_code(report: Report, built: Path, fira: Path) -> None:
    for text in CODE_SAMPLES:
        want = [(fixes.short_name(g[0]), *g[1:]) for g in shape(fira, text)]
        report.expect(shape(built, text) == want, f"Fira Code shaping changed in {text!r}")


def check_tables(report: Report, built: TTFont, fira: TTFont, cascadia: TTFont) -> None:
    for table, attrs in {
        "hhea": ("ascent", "descent", "lineGap"),
        "OS/2": ("sTypoAscender", "sTypoDescender", "sTypoLineGap", "usWinAscent", "usWinDescent", "usWeightClass"),
        "post": ("isFixedPitch",),
    }.items():
        for attr in attrs:
            report.expect(getattr(built[table], attr) == getattr(fira[table], attr), f"{table}.{attr} differs from Fira Code")
    os2, head = built["OS/2"], built["head"]
    report.expect(bool(os2.fsSelection & fixes.USE_TYPO_METRICS), "USE_TYPO_METRICS is not set")
    report.expect((os2.panose.bFamilyType, os2.panose.bProportion) == (2, 9), "PANOSE does not say monospaced Latin text")
    report.expect(bool(head.flags & fixes.INTEGER_PPEM), "head flags lack integer ppem")
    fira_widths = {a for a, _ in fira["hmtx"].metrics.values()} - {0}
    widths = {a for a, _ in built["hmtx"].metrics.values()} - {0}
    report.expect(widths <= fira_widths, f"advances outside Fira Code's {sorted(fira_widths)}: {sorted(widths - fira_widths)}")

    cmap, fira_cmap = built.getBestCmap(), fira.getBestCmap()
    report.expect(
        all(cmap.get(u) == fixes.short_name(g) for u, g in fira_cmap.items() if u != fixes.SOFT_HYPHEN),
        "a Fira Code character maps elsewhere",
    )
    report.expect(fixes.SOFT_HYPHEN not in cmap, "soft hyphen is still mapped")
    arabic = [u for u in cascadia.getBestCmap() if build.is_arabic(u) or u in build.SUPPORT]
    missing = [f"U+{u:04X}" for u in arabic if u not in cmap]
    report.expect(not missing, f"missing Arabic characters: {missing[:8]}")

    hmtx = built["hmtx"]
    invisible = [f"U+{u:04X}" for u in build.INVISIBLE if u not in cmap or hmtx[cmap[u]][0] != 0]
    report.expect(not invisible, f"joiners missing or not zero-width: {invisible}")

    names = {r.nameID: r.toUnicode() for r in built["name"].names if r.platformID == 3 and r.langID == 0x409}
    report.expect(names.get(16, names.get(1, "")).startswith(build.FAMILY), f"family name is {names.get(16, names.get(1))!r}")
    report.expect(not any("Cascadia" in names.get(i, "") for i in build.NAME_IDS), "a font name uses Cascadia")
    report.expect(not any("Fira" in names.get(i, "") for i in (1, 4, 6, 16)), "a font name still says Fira")
    credits = {8: build.AUTHOR, 9: build.AUTHOR, 10: build.DESCRIPTION, 11: build.HOMEPAGE, 12: build.AUTHOR_URL,
               13: build.LICENSE_DESCRIPTION, 14: build.LICENSE_URL}
    wrong = [i for i, text in credits.items() if names.get(i) != text]
    report.expect(not wrong, f"name IDs {wrong} do not credit Ramz Mono's author")
    notice = names.get(0, "")
    report.expect(
        notice.startswith(build.COPYRIGHT) and "The Fira Code Project Authors" in notice
        and "Microsoft Corporation" in notice and "Reserved Font Name Cascadia Code" in notice,
        "the copyright lacks Ramz Mono's notice or an upstream one",
    )
    report.expect(built["OS/2"].achVendID == build.VENDOR_ID, f"vendor ID is {built['OS/2'].achVendID!r}")
    localized = {r.toUnicode() for r in built["name"].names if r.langID == build.ARABIC_LANGUAGE}
    report.expect(any(n.startswith(build.arabic_name()) for n in localized), "Arabic family name missing")


def overflow(built: TTFont) -> str:
    """Counts Arabic letters (marks aside) reaching past Fira Code's line, for the report."""
    ascent, descent = built["hhea"].ascent, built["hhea"].descent
    glyph_set, classes = built.getGlyphSet(), built["GDEF"].table.GlyphClassDef.classDefs
    letters = {built.getBestCmap()[u] for u in range(0x0621, 0x064B) if u in built.getBestCmap()}
    below = above = 0
    for name in built.getGlyphOrder():
        if classes.get(name) == 3 or not (name in letters or name.startswith(("uni06", "uniFE", "uniFB"))):
            continue
        pen = BoundsPen(glyph_set)
        glyph_set[name].draw(pen)
        if pen.bounds:
            below += pen.bounds[1] < descent
            above += pen.bounds[3] > ascent
    return f"{below} letter shapes below the line, {above} above"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, default=build.DIST)
    parser.add_argument("--arabic-size", type=float, default=1.0)
    args = parser.parse_args()

    failed, checked = False, 0
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        cascadia_vf = build.extract(build.CASCADIA, build.CASCADIA_MEMBER, work)
        for weight in build.WEIGHTS:
            path = args.dir / build.output_name(weight)
            if not path.exists():
                continue
            checked += 1
            fira_path = build.extract(build.FIRA, build.fira_member(weight), work)
            reference = work / f"cascadia-{weight}.ttf"
            cascadia = build.cascadia_instance(cascadia_vf, weight)
            cascadia.save(reference)
            built, fira = TTFont(path), TTFont(fira_path)
            factor = args.arabic_size * fira["head"].unitsPerEm / cascadia["head"].unitsPerEm

            report = Report(path.name)
            cell = fira["hmtx"][fira.getBestCmap()[ord("a")]][0]
            check_arabic(report, path, reference, factor)
            check_cells(report, path, cell)
            check_lam_alef(report, path, built, cell)
            check_allah(report, path)
            check_alef_marks(report, path, built)
            check_marks_attach(report, path, built)
            check_mark_stacking(report, path, built)
            check_fixes(report, path, built)
            check_signs(report, path, built, cascadia, cell)
            check_code(report, path, fira_path)
            check_tables(report, built, fira, cascadia)
            status = "ok" if not report.failures else "FAILED"
            print(f"{report.label}: {status}; {overflow(built)}")
            for failure in report.failures:
                print(f"  - {failure}")
            failed |= bool(report.failures)
    if not checked:
        sys.exit(f"No builds to check in {args.dir}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
