"""Clean-ups on the merged font, for what FontBakery finds in Fira Code and Cascadia Code."""

from __future__ import annotations

import hashlib
import io

from fontTools import subset
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.removeOverlaps import removeOverlaps
from fontTools.ttLib.tables import otTables
from fontTools.ttLib.tables._g_l_y_f import flagOverlapSimple

# From the headers of Fira Code's features/ssNN.fea.
STYLISTIC_SETS = {
    "ss01": "Sans serif lowercase r",
    "ss02": "Less than/greater than with horizontal bar",
    "ss03": "Traditional ampersand",
    "ss04": "Lightweight dollar sign",
    "ss05": "Traditional at sign",
    "ss06": "Thin backslash",
    "ss07": "Regex matching operator",
    "ss08": "Gaps in double-triple equals",
    "ss09": "Restore <<= >>= ||= |= as arrows",
    "ss10": "Ligatures for Tl Fl fi fj fl ft",
}
INVALID_SCRIPTS = {"zinh", "zyyy"}
SOFT_HYPHEN = 0x00AD
# Combining overlays Fira Code draws as spacing glyphs inside their own cell.
OVERLAYS = (0x0335, 0x0336)
USE_TYPO_METRICS = 1 << 7
INTEGER_PPEM = 1 << 3
MAX_GLYPH_NAME = 31


def apply(font: TTFont) -> None:
    flatten_components(font)
    unmap_soft_hyphen(font)
    overlay_marks(font)
    removeOverlaps(font, glyphNames=shared_edges(font), removeHinting=True)
    drop_invalid_scripts(font)
    name_stylistic_sets(font)
    prune_unreachable(font)
    sort_features(font)
    fix_metrics(font)


def decompose(font: TTFont, name: str):
    glyph_set = font.getGlyphSet()
    recording = DecomposingRecordingPen(glyph_set)
    glyph_set[name].draw(recording)
    pen = TTGlyphPen(None)
    recording.replay(pen)
    glyph = pen.glyph()
    if glyph.numberOfContours > 0:
        glyph.flags[0] |= flagOverlapSimple
    return glyph


def transformed(component) -> bool:
    return hasattr(component, "transform") and component.transform != [[1, 0], [0, 1]]


def flatten_components(font: TTFont) -> None:
    """Points composite glyphs straight at simple ones; outlines a glyph if a transform is involved."""
    glyf = font["glyf"]

    def leaves(component, dx: int, dy: int):
        child = glyf[component.glyphName]
        if not child.isComposite():
            copy = type(component)()
            copy.__dict__.update(component.__dict__)
            copy.x, copy.y = component.x + dx, component.y + dy
            copy.flags &= ~0x0200  # USE_MY_METRICS only holds for the composite's own components
            return [copy]
        if transformed(component) or any(transformed(c) for c in child.components):
            raise ValueError
        return [leaf for c in child.components for leaf in leaves(c, component.x + dx, component.y + dy)]

    outlined = {}
    for name in font.getGlyphOrder():
        glyph = glyf[name]
        if not glyph.isComposite():
            continue
        nested = any(glyf[c.glyphName].isComposite() for c in glyph.components)
        if any(transformed(c) for c in glyph.components):
            outlined[name] = decompose(font, name)
        elif nested:
            try:
                glyph.components = [leaf for c in glyph.components for leaf in leaves(c, 0, 0)]
            except ValueError:
                outlined[name] = decompose(font, name)
    for name, glyph in outlined.items():
        glyf[name] = glyph
        glyph.recalcBounds(glyf)


def shared_edges(font: TTFont) -> list[str]:
    """Glyphs whose outline draws a segment twice: two contours sharing an edge, or a point repeated."""
    glyph_set, found = font.getGlyphSet(), []
    for name in font.getGlyphOrder():
        recording = DecomposingRecordingPen(glyph_set)
        glyph_set[name].draw(recording)
        seen, current, start = set(), None, None
        for operator, points in recording.value:
            if operator == "moveTo":
                current = start = points[0]
                continue
            if operator == "closePath" and current != start:
                points = (start,)
            elif operator in ("closePath", "endPath"):
                continue
            segment = (current, *points)
            key = min(segment, segment[::-1])
            if key in seen:
                found.append(name)
                break
            seen.add(key)
            current = points[-1]
    return found


def unmap_soft_hyphen(font: TTFont) -> None:
    """Hyphenation is the shaper's job; mapped, the glyph shows."""
    for table in font["cmap"].tables:
        table.cmap.pop(SOFT_HYPHEN, None)


def overlay_marks(font: TTFont) -> None:
    """Makes the combining strokes zero-width marks drawn over the character before them."""
    cmap, hmtx, glyf = font.getBestCmap(), font["hmtx"], font["glyf"]
    classes = font["GDEF"].table.GlyphClassDef.classDefs
    for codepoint in OVERLAYS:
        name = cmap.get(codepoint)
        if not name or hmtx[name][0] == 0:
            continue
        advance = hmtx[name][0]
        glyph_set = font.getGlyphSet()
        pen = TTGlyphPen(None)
        glyph_set[name].draw(TransformPen(pen, (1, 0, 0, 1, -advance, 0)))
        glyph = pen.glyph()
        glyf[name] = glyph
        glyph.recalcBounds(glyf)
        hmtx[name] = (0, glyph.xMin)
        classes[name] = 3


def drop_invalid_scripts(font: TTFont) -> None:
    for tag in ("GSUB", "GPOS"):
        scripts = font[tag].table.ScriptList
        scripts.ScriptRecord = [r for r in scripts.ScriptRecord if r.ScriptTag not in INVALID_SCRIPTS]
        scripts.ScriptCount = len(scripts.ScriptRecord)


def name_stylistic_sets(font: TTFont) -> None:
    name = font["name"]
    for record in font["GSUB"].table.FeatureList.FeatureRecord:
        label = STYLISTIC_SETS.get(record.FeatureTag)
        if not label:
            continue
        params = otTables.FeatureParamsStylisticSet()
        params.Version = 0
        params.UINameID = name.addMultilingualName({"en": label}, font, mac=False, minNameID=256)
        record.Feature.FeatureParams = params


def prune_unreachable(font: TTFont) -> None:
    """Drops glyphs no character or substitution reaches: merge leftovers and unused components."""
    options = subset.Options(
        layout_features=["*"],
        layout_scripts=["*"],
        name_IDs=["*"],
        name_languages=["*"],
        name_legacy=True,
        glyph_names=True,
        notdef_glyph=True,
        notdef_outline=True,
        hinting=True,
        legacy_kern=True,
        symbol_cmap=True,
        prune_unicode_ranges=False,
        recalc_bounds=True,
        canonical_order=False,
        passthrough_tables=True,
        drop_tables=[],
    )
    subsetter = subset.Subsetter(options)
    subsetter.populate(unicodes=font.getBestCmap().keys())
    subsetter.subset(font)


def fix_metrics(font: TTFont) -> None:
    os2, head = font["OS/2"], font["head"]
    glyf = font["glyf"]
    y_max = max(getattr(glyf[n], "yMax", 0) for n in font.getGlyphOrder())
    y_min = min(getattr(glyf[n], "yMin", 0) for n in font.getGlyphOrder())
    # Windows clips outside the win metrics; typo metrics keep its line spacing.
    os2.usWinAscent, os2.usWinDescent = max(os2.usWinAscent, y_max), max(os2.usWinDescent, -y_min)
    os2.fsSelection |= USE_TYPO_METRICS
    os2.panose.bFamilyType, os2.panose.bProportion = 2, 9  # Latin text, monospaced
    head.flags |= INTEGER_PPEM


def sort_features(font: TTFont) -> None:
    """Orders each FeatureList by tag, as the spec asks; the merge appended Cascadia's after Fira's."""
    for tag in ("GSUB", "GPOS"):
        table = font[tag].table
        records = table.FeatureList.FeatureRecord
        order = sorted(range(len(records)), key=lambda i: (records[i].FeatureTag, i))
        new_index = {old: new for new, old in enumerate(order)}
        table.FeatureList.FeatureRecord = [records[i] for i in order]
        for script in table.ScriptList.ScriptRecord:
            systems = [script.Script.DefaultLangSys] if script.Script.DefaultLangSys else []
            systems += [r.LangSys for r in script.Script.LangSysRecord]
            for system in systems:
                system.FeatureIndex = sorted(new_index[i] for i in system.FeatureIndex)
                if system.ReqFeatureIndex != 0xFFFF:
                    system.ReqFeatureIndex = new_index[system.ReqFeatureIndex]


def short_name(name: str) -> str:
    """A glyph name legacy tools accept: at most 31 characters, its suffix kept."""
    if len(name) <= MAX_GLYPH_NAME:
        return name
    digest = hashlib.sha1(name.encode()).hexdigest()
    base, dot, suffix = name.partition(".")
    tail = f"_{digest[:6]}" + (f".{suffix}" if dot else "")
    if len(tail) >= MAX_GLYPH_NAME:
        return f"g_{digest[:12]}"
    return base[: MAX_GLYPH_NAME - len(tail)] + tail


def shorten_glyph_names(font: TTFont) -> TTFont:
    """Renames long glyphs; tables refer to glyphs by id, so a reload under new names does it."""
    buffer = io.BytesIO()
    font.save(buffer)
    buffer.seek(0)
    renamed = TTFont(buffer)
    order = renamed.getGlyphOrder()
    new_order = [short_name(n) for n in order]
    if len(set(new_order)) != len(new_order):
        raise ValueError("shortened glyph names collide")
    renamed.setGlyphOrder(new_order)
    renamed.ensureDecompiled()
    return renamed
