#!/usr/bin/env python3
"""Build Ramz Mono: a developer font for Arabic and code, from Fira Code and Cascadia Code's Arabic."""

from __future__ import annotations

import argparse
import calendar
import time
import copy
import hashlib
import json
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path

import pathops
from fontTools import subset
from fontTools.pens.areaPen import AreaPen
from fontTools.merge import Merger
from fontTools.merge import Options as MergeOptions
from fontTools.misc.roundTools import otRound
from fontTools.misc.timeTools import timestampSinceEpoch
from fontTools.otlLib import builder as otl
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otBase, otTables
from fontTools.ttLib.tables._g_l_y_f import flagOverlapSimple
from fontTools.varLib import instancer

import fixes
import riyal

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "cache"
DIST = ROOT / "dist"


@dataclass(frozen=True)
class Source:
    url: str
    sha256: str

    @property
    def path(self) -> Path:
        return CACHE / self.url.rsplit("/", 1)[1]


FIRA = Source(
    "https://github.com/tonsky/FiraCode/releases/download/6.2/Fira_Code_v6.2.zip",
    "0949915ba8eb24d89fd93d10a7ff623f42830d7c5ffc3ecbf960e4ecad3e3e79",
)
CASCADIA = Source(
    "https://github.com/microsoft/cascadia-code/releases/download/v2407.24/CascadiaCode-2407.24.zip",
    "e67a68ee3386db63f48b9054bd196ea752bc6a4ebb4df35adce6733da50c8474",
)
CASCADIA_VERSION = "2407.24"
FAMILY = "Ramz Mono"
VERSION = "1.101"
RELEASE_DATE = "2026-12-14"  # stamped into every build, so an unchanged font gives the same file
# Who makes Ramz Mono, as every weight's name table states it.
AUTHOR = "Mohamed Elshiekh"
AUTHOR_URL = "https://m7mdra.sd"
HOMEPAGE = "https://m7mdra.sd/ramz-mono/"
SOURCE = "https://github.com/m7mdra/ramz-mono"
COPYRIGHT = f"Copyright (c) 2026, {AUTHOR} ({SOURCE})"
VENDOR_ID = "NONE"  # no registered vendor ID
LICENSE_URL = "https://openfontlicense.org"
LICENSE_DESCRIPTION = (
    f"This Font Software is licensed under the SIL Open Font License, Version 1.1. "
    f"This license is available with a FAQ at: {LICENSE_URL}"
)
DESCRIPTION = (
    f"A developer font for Arabic and code by {AUTHOR}. Latin and code ligatures from Fira Code by "
    "Nikita Prokopov, after Fira Mono by Carrois and Edenspiekermann; Arabic from Cascadia Code by Microsoft."
)
ARABIC_LANGUAGE = 0x0401  # Arabic, Saudi Arabia
LOCALIZED_IDS = (1, 4, 16)
CASCADIA_COPYRIGHT = (
    "Arabic: Copyright (c) 2019 - Present, Microsoft Corporation, "
    "with Reserved Font Name Cascadia Code"
)

WEIGHTS = {"Light": 300, "Regular": 400, "Retina": 450, "Medium": 500, "SemiBold": 600, "Bold": 700}

ARABIC_RANGES = (
    (0x0600, 0x06FF),
    (0x0750, 0x077F),
    (0x0870, 0x089F),
    (0x08A0, 0x08FF),
    (0xFB50, 0xFDFF),
    (0xFE70, 0xFEFF),
)
# Joiners, direction marks and the dotted circle: Arabic text needs them and Fira Code has none.
SUPPORT = (0x200C, 0x200D, 0x200E, 0x200F, 0x25CC)
# Punctuation in Arabic-script orthographies (Hyperglot) that Fira Code lacks: hyphen, prime, double prime.
PUNCTUATION = (0x2010, 0x2032, 0x2033)
HAMZA, HIGH_HAMZA, HAMZA_ABOVE = 0x0621, 0x0674, 0x0654
DAMMA, INVERTED_DAMMA = 0x064F, 0x0657
# The vowels people type: tanween, short vowels, shadda, sukun, superscript alef, inverted damma.
VOWELS = (*range(0x064B, 0x0653), 0x0670, INVERTED_DAMMA)

# Cascadia squeezes a short alef after an initial letter (calt), and lam-alef, into one column.
# One character per column takes calt out and widens lam-alef. Its squeezed forms also sit in
# aalt, where picking an alternate would bring the squeeze back.
DROPPED_FEATURES = {"calt", "aalt"}
TATWEEL = "uni0640"
ALLAH_LIGATURE = 0xFDF2
LIGATURE_MARGIN = 60
LIGATURE_STEM = 0.6  # share of the stem width a squeezed ligature gets back
LIGATURE_GAP = 0.5  # share of each gap between its stems it keeps
STEM_ROWS = (0.7, 0.8, 0.9)  # heights, as shares of the ligature's, where only its stems stand
SHADDA, SUPERSCRIPT_ALEF = "uni0651", "uni0670"
LAM, FEH, HEHS = 0x0644, 0x0641, (0x0647, 0x06C1)
# Format characters neither font draws; zero-width glyphs keep them from falling back.
INVISIBLE = (0x200C, 0x200D, 0x200E, 0x200F)

KEEP_TABLES = {"head", "hhea", "maxp", "OS/2", "hmtx", "cmap", "glyf", "loca", "post", "name", "GDEF", "GSUB", "GPOS"}
NAME_IDS = (1, 3, 4, 6, 16, 18, 21)


def is_arabic(codepoint: int) -> bool:
    return any(start <= codepoint <= end for start, end in ARABIC_RANGES)


def fetch(source: Source) -> Path:
    if not source.path.exists():
        CACHE.mkdir(exist_ok=True)
        print(f"Downloading {source.url}")
        partial = source.path.with_suffix(".part")
        with urllib.request.urlopen(source.url) as response, open(partial, "wb") as out:
            shutil.copyfileobj(response, out)
        partial.rename(source.path)
    digest = hashlib.sha256(source.path.read_bytes()).hexdigest()
    if digest != source.sha256:
        source.path.unlink()
        sys.exit(f"{source.path.name}: SHA-256 {digest} is not the pinned {source.sha256}")
    return source.path


def extract(source: Source, member: str, work: Path) -> Path:
    target = work / Path(member).name
    with zipfile.ZipFile(fetch(source)) as archive:
        target.write_bytes(archive.read(member))
    return target


def fira_member(weight: str) -> str:
    return f"ttf/FiraCode-{weight}.ttf"


CASCADIA_MEMBER = "ttf/CascadiaCode.ttf"


def cascadia_instance(cascadia_vf: Path, weight: str) -> TTFont:
    return instancer.instantiateVariableFont(TTFont(cascadia_vf), {"wght": WEIGHTS[weight]})


def feature_tags(font: TTFont) -> set[str]:
    return {r.FeatureTag for t in ("GSUB", "GPOS") if t in font for r in font[t].table.FeatureList.FeatureRecord}


def arabic_part(cascadia: TTFont, skip: set[int]) -> TTFont:
    wanted = [u for u in cascadia.getBestCmap() if (is_arabic(u) or u in SUPPORT or u in PUNCTUATION) and u not in skip]
    options = subset.Options(
        layout_features=sorted(feature_tags(cascadia) - DROPPED_FEATURES),
        layout_scripts=["arab"],
        hinting=False,
        glyph_names=True,
        notdef_outline=True,
    )
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=wanted)
    subsetter.subset(cascadia)
    for tag in [t for t in cascadia.keys() if t != "GlyphOrder" and t not in KEEP_TABLES]:
        del cascadia[tag]
    return cascadia


Transform = tuple[float, float, float, float, float, float]


def outline(glyph_set, parts: list[tuple[str, Transform]]):
    """Draws glyphs, flattened and transformed, into one simple glyph."""
    pen = TTGlyphPen(None)
    for name, transform in parts:
        recording = DecomposingRecordingPen(glyph_set)
        glyph_set[name].draw(recording)
        recording.replay(TransformPen(pen, transform))
    glyph = pen.glyph()
    # Flattened components and joined parts can overlap.
    if glyph.numberOfContours > 0:
        glyph.flags[0] |= flagOverlapSimple
    return glyph


def replace_glyphs(font: TTFont, outlines: dict, advance: int | None = None) -> None:
    glyf, hmtx = font["glyf"], font["hmtx"]
    for name, glyph in outlines.items():
        glyf[name] = glyph
        glyph.recalcBounds(glyf)
        width = hmtx[name][0] if advance is None else advance
        hmtx[name] = (width, glyph.xMin if glyph.numberOfContours else 0)


def bounds(glyph_set, name: str) -> tuple[float, float, float, float]:
    pen = BoundsPen(glyph_set)
    glyph_set[name].draw(pen)
    return pen.bounds


def widen_lam_alef(font: TTFont) -> None:
    """Draws lam-alef across two cells, one per letter, centred on the cell boundary.

    Cascadia draws it in one cell with a zero-width alef half; in a terminal that leaves the alef's
    cell empty. A lam that joins the letter before reaches back to it with a stretch of tatweel.
    """
    glyph_set = font.getGlyphSet()
    cell = font["hmtx"][TATWEEL][0]
    half = cell // 2
    rlig = [g for g in font.getGlyphOrder() if g.endswith(".rlig")]
    lams = [g for g in rlig if g.endswith((".init.rlig", ".medi.rlig"))]
    alefs = [g for g in rlig if g not in lams]
    bar_left, _, bar_right, _ = bounds(glyph_set, TATWEEL)

    outlines = {name: outline(glyph_set, [(name, (1, 0, 0, 1, half, 0))]) for name in alefs}
    for name in lams:
        parts = [(name, (1, 0, 0, 1, -half, 0))]
        if name.endswith(".medi.rlig"):
            start = bounds(glyph_set, name)[2] - half - 150
            scale = (bar_right - start) / (bar_right - bar_left)
            parts.append((TATWEEL, (scale, 0, 0, 1, start - bar_left * scale, 0)))
        outlines[name] = outline(glyph_set, parts)
    replace_glyphs(font, outlines, advance=cell)

    # Cascadia attaches the alef half to the lam as a mark; as a mark it would also lose its width.
    classes = font["GDEF"].table.GlyphClassDef.classDefs
    for name in rlig:
        classes[name] = 1
    font.ensureDecompiled()
    drop_marks(font, set(alefs))
    shift_base_anchors(font["GPOS"].table, {**{g: half for g in alefs}, **{g: -half for g in lams}})
    anchor_alef_halves(font, alefs, reference=positional_forms(font, "fina")[font.getBestCmap()[0x0627]])


def stroke_end(glyph, top: bool) -> float:
    """The x of a glyph's highest (or lowest) on-curve points: where its stroke ends."""
    points = [p for p, flag in zip(glyph.coordinates, glyph.flags) if flag & 1]
    edge = max(y for _, y in points) if top else min(y for _, y in points)
    near = [x for x, y in points if abs(y - edge) <= 60]
    return sum(near) / len(near)


def anchor_alef_halves(font: TTFont, alefs: list[str], reference: str) -> None:
    """Gives the alef halves the attachment points of a plain final alef, moved onto their stroke.

    As marks they had none; a vowel typed on the alef of lam-alef would otherwise float beside it.
    """
    glyf, order = font["glyf"], font.getReverseGlyphMap()
    reference_top = glyf[reference].yMax
    for lookup in font["GPOS"].table.LookupList.Lookup:
        for subtable in lookup.SubTable:
            subtable = getattr(subtable, "ExtSubTable", subtable)
            if not hasattr(subtable, "BaseCoverage") or reference not in subtable.BaseCoverage.glyphs:
                continue
            records = dict(zip(subtable.BaseCoverage.glyphs, subtable.BaseArray.BaseRecord))
            for name in alefs:
                glyph = glyf[name]
                record = otTables.BaseRecord()
                record.BaseAnchor = []
                for ref in records[reference].BaseAnchor:
                    anchor = otTables.Anchor()
                    anchor.Format = 1
                    top = ref.YCoordinate > glyf[reference].yMax / 2
                    anchor.XCoordinate = otRound(stroke_end(glyph, top))
                    anchor.YCoordinate = ref.YCoordinate - (reference_top - glyph.yMax if top else 0)
                    record.BaseAnchor.append(anchor)
                records[name] = record
            # Coverage must stay sorted by glyph id.
            names = sorted(records, key=order.__getitem__)
            subtable.BaseCoverage.glyphs = names
            subtable.BaseArray.BaseRecord = [records[n] for n in names]
            subtable.BaseArray.BaseCount = len(names)


def positional_forms(font: TTFont, tag: str) -> dict[str, str]:
    gsub = font["GSUB"].table
    indices = {i for r in gsub.FeatureList.FeatureRecord if r.FeatureTag == tag for i in r.Feature.LookupListIndex}
    forms: dict[str, str] = {}
    for index in sorted(indices):
        for subtable in gsub.LookupList.Lookup[index].SubTable:
            forms.update(getattr(getattr(subtable, "ExtSubTable", subtable), "mapping", {}))
    return forms


def add_allah_marks(font: TTFont) -> None:
    """Adds shadda and superscript alef over the second lam of Allah, letters keeping their cells.

    Unicode UTN #46 asks for an isolated alef before lam lam heh; Arabic fonts go wider, and so does
    this one: any lam lam heh whose first lam starts a joined group (Allah, billah, lillah) and
    falillah. A mark or a joiner inside the word stops it, as the note asks.
    """
    font.ensureDecompiled()
    cmap, gsub = font.getBestCmap(), font["GSUB"].table
    init, medi, fina = (positional_forms(font, tag) for tag in ("init", "medi", "fina"))
    lam_init, lam_medi, feh_init = [init[cmap[LAM]]], [medi[cmap[LAM]]], [init[cmap[FEH]]]
    hehs = [fina[cmap[u]] for u in HEHS if u in cmap]
    zwj = [cmap[0x200D]]
    glyph_ids = font.getReverseGlyphMap()

    insert = otl.buildLookup([otl.buildMultipleSubstSubtable({lam_medi[0]: [lam_medi[0], SHADDA, SUPERSCRIPT_ALEF]})])
    gsub.LookupList.Lookup.append(insert)
    insert_index = len(gsub.LookupList.Lookup) - 1

    def rule(backtrack, inputs, lookahead, second_lam=None):
        subtable = otTables.ChainContextSubst()
        subtable.Format = 3
        # Backtrack runs from the nearest glyph outwards.
        subtable.BacktrackCoverage = [otl.buildCoverage(g, glyph_ids) for g in reversed(backtrack)]
        subtable.InputCoverage = [otl.buildCoverage(g, glyph_ids) for g in inputs]
        subtable.LookAheadCoverage = [otl.buildCoverage(g, glyph_ids) for g in lookahead]
        records = []
        if second_lam is not None:
            record = otTables.SubstLookupRecord()
            record.SequenceIndex, record.LookupListIndex = second_lam, insert_index
            records.append(record)
        subtable.SubstLookupRecord = records
        subtable.BacktrackGlyphCount = len(backtrack)
        subtable.InputGlyphCount = len(inputs)
        subtable.LookAheadGlyphCount = len(lookahead)
        subtable.SubstCount = len(records)
        return subtable

    # Shapers skip a joiner while matching, so a joiner inside the word is matched first, by rules
    # that change nothing.
    blockers = [
        rule([], [lam_init, zwj, lam_medi], [hehs]),
        rule([], [lam_init, lam_medi], [zwj, hehs]),
        rule([feh_init, zwj], [lam_medi, lam_medi], [hehs]),
        rule([feh_init], [lam_medi, zwj, lam_medi], [hehs]),
        rule([feh_init], [lam_medi, lam_medi], [zwj, hehs]),
    ]
    marks = [rule([], [lam_init, lam_medi], [hehs], 1), rule([feh_init], [lam_medi, lam_medi], [hehs], 1)]
    chain = otl.buildLookup([*blockers, *marks])
    gsub.LookupList.Lookup.append(chain)
    gsub.LookupList.LookupCount = len(gsub.LookupList.Lookup)

    for feature in gsub.FeatureList.FeatureRecord:
        if feature.FeatureTag == "rlig":
            feature.Feature.LookupListIndex.append(len(gsub.LookupList.Lookup) - 1)
            feature.Feature.LookupCount = len(feature.Feature.LookupListIndex)


def anchor_uncovered_bases(font: TTFont) -> None:
    """Gives every letter the attachment points Cascadia leaves out, from its own outline.

    Cascadia anchors marks on some letters only; elsewhere a mark keeps its default place, which
    collides with tall or dotted letters (dhal, tah, kaf, Farsi yeh) and puts a superscript alef inside
    most letters.
    Uncovered letters get a point centred over their ink, as far above (or below) it as the median
    covered letter.
    """
    font.ensureDecompiled()
    glyph_set, ids = font.getGlyphSet(), font.getReverseGlyphMap()
    classes = font["GDEF"].table.GlyphClassDef.classDefs
    # Shapers treat a glyph the class table leaves out as a base, and Cascadia leaves most out.
    ink = {name: bounds(glyph_set, name) for name in font.getGlyphOrder() if classes.get(name, 1) == 1}
    bases = sorted((n for n, b in ink.items() if b), key=ids.__getitem__)
    covered: dict[str, set[str]] = {}

    for lookup in font["GPOS"].table.LookupList.Lookup:
        for subtable in lookup.SubTable:
            subtable = getattr(subtable, "ExtSubTable", subtable)
            if not hasattr(subtable, "BaseCoverage"):
                continue
            marks = set(subtable.MarkCoverage.glyphs)
            records = dict(zip(subtable.BaseCoverage.glyphs, subtable.BaseArray.BaseRecord))
            known = [(n, r) for n, r in records.items() if ink.get(n) and all(a is not None for a in r.BaseAnchor)]
            if not known:
                continue
            new = {}
            for index in range(subtable.ClassCount):
                ys = sorted(r.BaseAnchor[index].YCoordinate for _, r in known)
                top = ys[len(ys) // 2] > 500
                gaps = sorted(
                    r.BaseAnchor[index].YCoordinate - ink[n][3] if top else ink[n][1] - r.BaseAnchor[index].YCoordinate
                    for n, r in known
                )
                gap = gaps[len(gaps) // 2]
                for name in bases:
                    if name in records or any(name in covered.get(m, ()) for m in marks):
                        continue
                    x_min, y_min, x_max, y_max = ink[name]
                    anchor = otTables.Anchor()
                    anchor.Format = 1
                    anchor.XCoordinate = otRound((x_min + x_max) / 2)
                    anchor.YCoordinate = otRound(y_max + gap if top else y_min - gap)
                    new.setdefault(name, [None] * subtable.ClassCount)[index] = anchor
            for name, anchors in new.items():
                record = otTables.BaseRecord()
                record.BaseAnchor = anchors
                records[name] = record
            names = sorted(records, key=ids.__getitem__)
            subtable.BaseCoverage.glyphs = names
            subtable.BaseArray.BaseRecord = [records[n] for n in names]
            subtable.BaseArray.BaseCount = len(names)
            for mark in marks:
                covered.setdefault(mark, set()).update(names)


def repair_colliding_anchors(font: TTFont, limit: float = 0.02) -> None:
    """Moves attachment points whose mark lands on the letter's outline (dots, hamza) clear of it.

    Cascadia places tanween fath and superscript alef low, which suits letters without dots and
    hits the dots of the rest. A colliding point keeps its x and moves up (or down) to the letter's
    ink plus the gap the lookup keeps on letters it does not hit.
    """
    glyph_set, paths = font.getGlyphSet(), {}
    vowels = {font.getBestCmap()[u] for u in VOWELS if u in font.getBestCmap()}

    def path(name: str, dx: float = 0, dy: float = 0) -> pathops.Path:
        if name not in paths:
            recording, drawn = DecomposingRecordingPen(glyph_set), pathops.Path()
            glyph_set[name].draw(recording)
            recording.replay(drawn.getPen())
            paths[name] = drawn
        moved = pathops.Path()
        paths[name].draw(TransformPen(moved.getPen(), (1, 0, 0, 1, dx, dy)))
        return moved

    def area(drawn: pathops.Path) -> float:
        pen = AreaPen()
        drawn.draw(pen)
        return abs(pen.value)

    def hits(base: str, anchor, mark: str, mark_anchor) -> bool:
        placed = path(mark, anchor.XCoordinate - mark_anchor.XCoordinate, anchor.YCoordinate - mark_anchor.YCoordinate)
        own = area(placed)
        return own > 0 and area(pathops.op(placed, path(base), pathops.PathOp.INTERSECTION)) > limit * own

    font.ensureDecompiled()
    for lookup in font["GPOS"].table.LookupList.Lookup:
        for subtable in lookup.SubTable:
            subtable = getattr(subtable, "ExtSubTable", subtable)
            if not hasattr(subtable, "BaseCoverage"):
                continue
            marks = list(zip(subtable.MarkCoverage.glyphs, subtable.MarkArray.MarkRecord))
            for index in range(subtable.ClassCount):
                # Only the typed vowels decide; rare marks sharing the class would move them all.
                members = [(m, r.MarkAnchor) for m, r in marks if r.Class == index and r.MarkAnchor is not None and m in vowels]
                if not members:
                    continue
                records = [
                    (name, record.BaseAnchor[index])
                    for name, record in zip(subtable.BaseCoverage.glyphs, subtable.BaseArray.BaseRecord)
                    if record.BaseAnchor[index] is not None and bounds(glyph_set, name)
                ]
                colliding = {n for n, a in records if any(hits(n, a, m, ma) for m, ma in members)}
                clear = [(n, a) for n, a in records if n not in colliding]
                if not colliding or not clear:
                    continue
                ys = sorted(a.YCoordinate for _, a in records)
                top = ys[len(ys) // 2] > 500
                gaps = sorted(
                    a.YCoordinate - bounds(glyph_set, n)[3] if top else bounds(glyph_set, n)[1] - a.YCoordinate
                    for n, a in clear
                )
                gap = gaps[len(gaps) // 2]
                for name, anchor in records:
                    if name not in colliding:
                        continue
                    _, y_min, _, y_max = bounds(glyph_set, name)
                    anchor.YCoordinate = otRound(y_max + gap if top else y_min - gap)
                    for _ in range(10):
                        if not any(hits(name, anchor, m, ma) for m, ma in members):
                            break
                        anchor.YCoordinate += 50 if top else -50


def add_invisible(font: TTFont) -> None:
    """Adds empty zero-width glyphs for the joiners and direction marks."""
    missing = [u for u in INVISIBLE if u not in font.getBestCmap()]
    if not missing:
        return
    names = [f"uni{u:04X}" for u in missing]
    font.setGlyphOrder(font.getGlyphOrder() + names)
    for name in names:
        font["glyf"][name] = TTGlyphPen(None).glyph()
        font["hmtx"][name] = (0, 0)
    for table in font["cmap"].tables:
        if table.isUnicode():
            table.cmap.update(dict(zip(missing, names)))


def drop_marks(font: TTFont, names: set[str]) -> None:
    """Takes glyphs out of every mark role: attaching, being attached to as a mark, and the mark
    filtering sets.

    Core Text applies mark-to-mark positioning without checking glyph classes, so a former mark left
    in Mark2Coverage still pulls the next mark onto it.
    """
    table = font["GPOS"].table
    gdef = font["GDEF"].table
    for coverage in gdef.MarkGlyphSetsDef.Coverage if gdef.MarkGlyphSetsDef else []:
        coverage.glyphs = [g for g in coverage.glyphs if g not in names]
    roles = (
        ("MarkCoverage", "MarkArray", "MarkRecord", "MarkCount"),
        ("Mark1Coverage", "Mark1Array", "MarkRecord", "MarkCount"),
        ("Mark2Coverage", "Mark2Array", "Mark2Record", "Mark2Count"),
    )
    for lookup in table.LookupList.Lookup:
        for subtable in lookup.SubTable:
            subtable = getattr(subtable, "ExtSubTable", subtable)
            for coverage_attr, array_attr, records_attr, count_attr in roles:
                coverage = getattr(subtable, coverage_attr, None)
                if coverage is None:
                    continue
                array = getattr(subtable, array_attr)
                kept = [(g, r) for g, r in zip(coverage.glyphs, getattr(array, records_attr)) if g not in names]
                coverage.glyphs = [g for g, _ in kept]
                setattr(array, records_attr, [r for _, r in kept])
                setattr(array, count_attr, len(kept))


def fix_high_hamza(font: TTFont) -> None:
    """High hamza is a spacing letter; Cascadia draws it as the hamza-above mark. It becomes hamza,
    raised to where hamza above sits."""
    cmap = font.getBestCmap()
    if not {HAMZA, HIGH_HAMZA, HAMZA_ABOVE} <= set(cmap):
        return
    glyph_set = font.getGlyphSet()
    name, hamza = cmap[HIGH_HAMZA], cmap[HAMZA]
    _, low, _, high = bounds(glyph_set, hamza)
    _, above_low, _, above_high = bounds(glyph_set, cmap[HAMZA_ABOVE])
    raise_by = (above_low + above_high) / 2 - (low + high) / 2
    replace_glyphs(font, {name: outline(glyph_set, [(hamza, (1, 0, 0, 1, 0, raise_by))])}, advance=font["hmtx"][hamza][0])
    font["GDEF"].table.GlyphClassDef.classDefs[name] = 1
    font.ensureDecompiled()
    drop_marks(font, {name})


def add_inverted_damma(font: TTFont) -> None:
    """Urdu's inverted damma, which Cascadia lacks: its damma turned half a circle, placed like it."""
    cmap = font.getBestCmap()
    if INVERTED_DAMMA in cmap or DAMMA not in cmap:
        return
    glyph_set, damma, name = font.getGlyphSet(), cmap[DAMMA], f"uni{INVERTED_DAMMA:04X}"
    x_min, y_min, x_max, y_max = bounds(glyph_set, damma)
    glyph = outline(glyph_set, [(damma, (-1, 0, 0, -1, x_min + x_max, y_min + y_max))])
    font.setGlyphOrder(font.getGlyphOrder() + [name])
    font["glyf"][name] = glyph
    glyph.recalcBounds(font["glyf"])
    font["hmtx"][name] = (font["hmtx"][damma][0], glyph.xMin)
    for table in font["cmap"].tables:
        if table.isUnicode():
            table.cmap[INVERTED_DAMMA] = name
    gdef = font["GDEF"].table
    gdef.GlyphClassDef.classDefs[name] = 3
    # Mark-to-mark lookups filter by these sets; outside them the copied records never fire.
    for coverage in gdef.MarkGlyphSetsDef.Coverage if gdef.MarkGlyphSetsDef else []:
        if damma in coverage.glyphs:
            coverage.glyphs.append(name)
    font.ensureDecompiled()
    # The new glyph has the highest id, so appending keeps each coverage sorted.
    roles = (("MarkCoverage", "MarkArray", "MarkRecord"), ("Mark1Coverage", "Mark1Array", "MarkRecord"),
             ("Mark2Coverage", "Mark2Array", "Mark2Record"))
    for lookup in font["GPOS"].table.LookupList.Lookup:
        for subtable in lookup.SubTable:
            subtable = getattr(subtable, "ExtSubTable", subtable)
            for coverage_attr, array_attr, records_attr in roles:
                coverage = getattr(subtable, coverage_attr, None)
                if coverage is None or damma not in coverage.glyphs:
                    continue
                records = getattr(getattr(subtable, array_attr), records_attr)
                records.append(copy.deepcopy(records[coverage.glyphs.index(damma)]))
                coverage.glyphs.append(name)


def fit_allah_ligature(font: TTFont) -> None:
    """Squeezes the Allah ligature into its own cell; Cascadia draws it across two.

    The squeeze thins its stems, so the outline is thickened sideways by part of what it lost, as far
    as the gaps between the stems allow.
    """
    cmap = font.getBestCmap()
    name = cmap.get(ALLAH_LIGATURE)
    if name is None:
        return
    glyph_set, cell = font.getGlyphSet(), font["hmtx"][name][0]
    x_min, _, x_max, _ = bounds(glyph_set, name)
    alef_left, _, alef_right, _ = bounds(glyph_set, cmap[0x0627])
    room, width = cell - 2 * LIGATURE_MARGIN, x_max - x_min
    keep = LIGATURE_STEM * (alef_right - alef_left)
    original = glyph_path(glyph_set, name)
    # Widening by w narrows each gap by w after a squeeze of (room - w) / width; solved for the share kept.
    share = (1 - LIGATURE_GAP) * stem_gap(original) / width
    widen = min(keep * (1 - (room - keep) / (width - keep)), share * room / (1 + share))
    scale = (room - widen) / width
    path = original.transform(scale, 0, 0, 1, LIGATURE_MARGIN - x_min * scale, 0)
    path = pathops.op(path, path.transform(1, 0, 0, 1, widen, 0), pathops.PathOp.UNION)
    path.simplify(fix_winding=True, clockwise=True)
    pen = TTGlyphPen(None)
    path.draw(Cu2QuPen(pen, max_err=1.0, reverse_direction=False))
    replace_glyphs(font, {name: pen.glyph()})
    font.ensureDecompiled()
    for lookup in font["GPOS"].table.LookupList.Lookup:
        for subtable in lookup.SubTable:
            subtable = getattr(subtable, "ExtSubTable", subtable)
            coverage = getattr(subtable, "LigatureCoverage", None)
            if coverage is None or name not in coverage.glyphs:
                continue
            attach = subtable.LigatureArray.LigatureAttach[coverage.glyphs.index(name)]
            for anchor in [a for record in attach.ComponentRecord for a in record.LigatureAnchor if a is not None]:
                anchor.XCoordinate = otRound(LIGATURE_MARGIN + (anchor.XCoordinate - x_min) * scale + widen / 2)
                anchor.Format = 1
                for attr in ("AnchorPoint", "XDeviceTable", "YDeviceTable"):
                    if hasattr(anchor, attr):
                        delattr(anchor, attr)


def glyph_path(glyph_set, name: str) -> pathops.Path:
    path = pathops.Path()
    recording = DecomposingRecordingPen(glyph_set)
    glyph_set[name].draw(recording)
    recording.replay(path.getPen())
    return path


def slice_pieces(path: pathops.Path, share: float) -> list[tuple[float, float, float, float]]:
    """Bounds of the outline's pieces in a one-unit band at a share of its height, left to right."""
    x_min, y_min, x_max, y_max = path.bounds
    y = y_min + (y_max - y_min) * share
    band = pathops.Path()
    pen = band.getPen()
    pen.moveTo((x_min - 1, y))
    pen.lineTo((x_max + 1, y))
    pen.lineTo((x_max + 1, y + 1))
    pen.lineTo((x_min - 1, y + 1))
    pen.closePath()
    return sorted(c.bounds for c in pathops.op(path, band, pathops.PathOp.INTERSECTION).contours)


def stem_gap(path: pathops.Path) -> float:
    """The narrowest gap between the stems; 0 where the rows find none."""
    gaps = [b[0] - a[2] for share in STEM_ROWS for a, b in pairwise(slice_pieces(path, share)) if b[0] > a[2]]
    return min(gaps, default=0.0)


def position_marks_in_default_script(font: TTFont) -> None:
    """Registers mark positioning for the default script too: a mark on a dotted circle has no
    Arabic letter to make its run Arabic."""
    gpos = font["GPOS"].table
    records = {r.ScriptTag: r for r in gpos.ScriptList.ScriptRecord}
    arabic = records["arab"].Script.DefaultLangSys
    features = [i for i in arabic.FeatureIndex if gpos.FeatureList.FeatureRecord[i].FeatureTag in ("mark", "mkmk")]
    if "DFLT" not in records:
        script = otTables.Script()
        script.DefaultLangSys = otTables.LangSys()
        script.DefaultLangSys.LookupOrder = None
        script.DefaultLangSys.ReqFeatureIndex = 0xFFFF
        script.DefaultLangSys.FeatureIndex = []
        script.LangSysRecord, script.LangSysCount = [], 0
        record = otTables.ScriptRecord()
        record.ScriptTag, record.Script = "DFLT", script
        gpos.ScriptList.ScriptRecord.insert(0, record)
        gpos.ScriptList.ScriptCount = len(gpos.ScriptList.ScriptRecord)
        records["DFLT"] = record
    default = records["DFLT"].Script.DefaultLangSys
    default.FeatureIndex = sorted(set(default.FeatureIndex) | set(features))
    default.FeatureCount = len(default.FeatureIndex)


def shift_base_anchors(table: otBase.BaseTable, shifts: dict[str, int]) -> None:
    for lookup in table.LookupList.Lookup:
        for subtable in lookup.SubTable:
            subtable = getattr(subtable, "ExtSubTable", subtable)
            if not hasattr(subtable, "BaseCoverage"):
                continue
            for name, record in zip(subtable.BaseCoverage.glyphs, subtable.BaseArray.BaseRecord):
                for anchor in record.BaseAnchor:
                    if anchor is not None and name in shifts:
                        anchor.XCoordinate += shifts[name]


def scale_height(font: TTFont, factor: float) -> None:
    """Scales outlines and mark anchors vertically; widths stay as drawn."""
    glyph_set = font.getGlyphSet()
    outlines = {name: outline(glyph_set, [(name, (1, 0, 0, factor, 0, 0))]) for name in font.getGlyphOrder()}
    replace_glyphs(font, outlines)
    font.ensureDecompiled()
    scale_positions(font["GPOS"].table, factor)


def scale_positions(table: otBase.BaseTable, factor: float) -> None:
    seen: set[int] = set()

    def visit(node: object) -> None:
        if id(node) in seen:
            return
        seen.add(id(node))
        if isinstance(node, otTables.Anchor):
            node.YCoordinate = otRound(node.YCoordinate * factor)
            # Contour points and device tables no longer match the scaled outlines.
            node.Format = 1
            for attr in ("AnchorPoint", "XDeviceTable", "YDeviceTable"):
                if hasattr(node, attr):
                    delattr(node, attr)
        elif isinstance(node, otBase.ValueRecord):
            for attr in ("YPlacement", "YAdvance"):
                if hasattr(node, attr):
                    setattr(node, attr, otRound(getattr(node, attr) * factor))
        elif isinstance(node, (list, tuple)):
            for item in node:
                visit(item)
        elif isinstance(node, otBase.BaseTable):
            for value in vars(node).values():
                visit(value)

    visit(table)


def check_cell(fira: TTFont, arabic: TTFont) -> None:
    cell = fira["hmtx"][fira.getBestCmap()[ord("a")]][0]
    widths = {advance for advance, _ in arabic["hmtx"].metrics.values()} - {0}
    if widths != {cell}:
        sys.exit(f"Arabic advances {sorted(widths)} do not match Fira Code's {cell}-unit cell")


def merge(fira_path: Path, arabic: TTFont, work: Path) -> TTFont:
    arabic_path = work / "arabic.ttf"
    arabic.save(arabic_path)
    return Merger(options=MergeOptions(drop_tables=["DSIG", "STAT"])).merge([str(fira_path), str(arabic_path)])


def finish(merged: TTFont, fira: TTFont) -> TTFont:
    # The merger widens the line to fit both fonts; keep Fira Code's.
    merged["hhea"] = copy.deepcopy(fira["hhea"])
    merged["OS/2"] = copy.deepcopy(fira["OS/2"])
    merged["OS/2"].achVendID = VENDOR_ID
    for attr in ("italicAngle", "underlinePosition", "underlineThickness", "isFixedPitch"):
        setattr(merged["post"], attr, getattr(fira["post"], attr))
    rename(merged)
    merged["head"].fontRevision = float(VERSION)
    fixes.apply(merged)
    merged["OS/2"].recalcUnicodeRanges(merged)
    merged["OS/2"].recalcCodePageRanges(merged)
    font = fixes.shorten_glyph_names(merged)
    stamp = timestampSinceEpoch(calendar.timegm(time.strptime(RELEASE_DATE, "%Y-%m-%d")))
    font["head"].created = font["head"].modified = stamp
    font.recalcTimestamp = False
    return font


def arabic_name() -> str:
    return json.loads((ROOT / "data" / "names.json").read_text(encoding="utf-8"))[FAMILY]


def rename(font: TTFont) -> None:
    family, ps_family = FAMILY, FAMILY.replace(" ", "")
    name = font["name"]
    for record in font["name"].names:
        text = record.toUnicode()
        if record.nameID in NAME_IDS:
            text = text.replace("Fira Code", family).replace("FiraCode", ps_family)
        elif record.nameID == 0:
            text = f"{COPYRIGHT}. Latin: {text.rstrip('.')}. {CASCADIA_COPYRIGHT}"
        elif record.nameID == 5:
            text = f"Version {VERSION}; Fira Code 6.2, Arabic from Cascadia Code {CASCADIA_VERSION}"
        else:
            continue
        record.string = text
    for name_id, text in ((8, AUTHOR), (9, AUTHOR), (10, DESCRIPTION), (11, HOMEPAGE), (12, AUTHOR_URL),
                          (13, LICENSE_DESCRIPTION), (14, LICENSE_URL)):
        name.setName(text, name_id, 3, 1, 0x409)
    postscript = name.getDebugName(6)
    for record in [r for r in name.names if r.nameID == 3]:
        record.string = f"{VERSION};{postscript}"
    arabic = arabic_name()
    for record in [r for r in name.names if r.platformID == 3 and r.langID == 0x409 and r.nameID in LOCALIZED_IDS]:
        name.setName(record.toUnicode().replace(family, arabic), record.nameID, 3, 1, ARABIC_LANGUAGE)


def output_name(weight: str) -> str:
    return f"{FAMILY.replace(' ', '')}-{weight}.ttf"


def build(weights: list[str], size: float, out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    built = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        cascadia_vf = extract(CASCADIA, CASCADIA_MEMBER, work)
        for weight in weights:
            fira_path = extract(FIRA, fira_member(weight), work)
            fira = TTFont(fira_path)
            arabic = arabic_part(cascadia_instance(cascadia_vf, weight), set(fira.getBestCmap()))
            add_invisible(arabic)
            fit_allah_ligature(arabic)
            fix_high_hamza(arabic)
            add_inverted_damma(arabic)
            widen_lam_alef(arabic)
            add_allah_marks(arabic)
            anchor_uncovered_bases(arabic)
            repair_colliding_anchors(arabic)
            position_marks_in_default_script(arabic)
            check_cell(fira, arabic)
            upm = fira["head"].unitsPerEm
            # Both fonts share a 1200-unit cell, so only the height is scaled: by the ratio of the
            # em squares, Arabic keeps the size Cascadia Code gives it next to its Latin.
            scale_height(arabic, size * upm / arabic["head"].unitsPerEm)
            arabic["head"].unitsPerEm = upm
            merged = merge(fira_path, arabic, work)
            riyal.add(merged)
            merged = finish(merged, fira)
            target = out / output_name(weight)
            merged.save(target)
            built.append(target)
            print(f"Built {target}")
    return built


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights", nargs="+", choices=list(WEIGHTS), default=list(WEIGHTS))
    parser.add_argument(
        "--arabic-size",
        type=float,
        default=1.0,
        help="Arabic height relative to Cascadia Code's; 0.81 keeps the common letters inside Fira Code's line",
    )
    parser.add_argument("--out", type=Path, default=DIST)
    args = parser.parse_args()
    build(args.weights, args.arabic_size, args.out)


if __name__ == "__main__":
    main()
